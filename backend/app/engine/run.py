"""Investigation run orchestration: text track + XBRL track -> verified, fingerprinted findings."""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..alignment.align import ALIGN_THRESHOLD, align, pair_score
from ..alignment.tables import find_table_counterpart
from ..alignment.textsearch import SentenceIndex
from ..claims.extractor import EXTRACTOR_VERSION, normalize_for_hash
from ..logging_setup import log
from ..processing.pipeline import PIPELINE_VERSION as TABLE_VERSION
from ..models import (
    Claim, Comparison, FinancialFact, Filing, FilingDocument, FilingSection, Finding, FindingEvidence, Investigation, InvestigationRun,
    ReviewEvent,
)
from ..retrieval.hybrid import claim_vectors, find_counterpart, search_topic
from ..retrieval.topics import Topic, concept_label, get_topic
from . import classifier as C
from .context import ContextInput, between, run_checks, subject_terms_for
from .naming import claim_figure_subject, display_subject, excerpt, sentence_case
from .evidence import EvidenceItem, claim_evidence, context_evidence, coverage, fact_evidence, signal
from .numeric import (
    DEFAULT_CHANGE_THRESHOLD, FactComparison, consecutive_checks, explanation_detectors, load_facts, pair_numbers, same_period_checks,
)
from .periods import FiscalCalendar, from_fact
from .semantic import compare_text, nli_enabled
from .temporal_relation import allows_contradiction, claim_periods, relation

logger = logging.getLogger(__name__)
ANNUAL_FORMS = ("10-K", "10-K/A", "10-KT")
COUNTERPART_DENSE = 0.80
# Below this meaning similarity two statements share a topic, not a statement: the structural parts of the alignment score
# (same subject, type, section, unit) can lift such a pair over the threshold on their own. Set from the Phase 11 review of
# the development investigations (garbage pairs 0.56-0.74 dense, all ambiguous or under 0.70; true pairs from 0.727).
WEAK_DENSE = 0.70
OMISSION_NOTE = "Absence from the later filing is not proof of concealment; the subject may have been resolved, merged into other text or judged immaterial."


@dataclass
class Draft:
    category: str
    outcome: str
    subject: str
    title: str
    explanation: str
    earlier: Filing | None
    later: Filing | None
    earlier_claim: Claim | None = None
    later_claim: Claim | None = None
    earlier_fact_id: int | None = None
    later_fact_id: int | None = None
    earlier_period: dict = field(default_factory=dict)
    later_period: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    numeric: dict = field(default_factory=dict)
    alignment: dict = field(default_factory=dict)
    strength: float = 0.5
    alignment_score: float = 1.0
    evidence: list[EvidenceItem] = field(default_factory=list)
    fingerprint_parts: tuple = ()
    comparison_id: int | None = None
    numeric_source: bool = False


def default_config(cfg: dict | None) -> dict:
    cfg = dict(cfg or {})
    cfg.setdefault("change_threshold", DEFAULT_CHANGE_THRESHOLD)
    cfg.setdefault("point_threshold", 1.0)  # percentage points, for rates
    cfg.setdefault("align_threshold", ALIGN_THRESHOLD)
    cfg.setdefault("use_nli", nli_enabled())
    cfg.setdefault("top_k", 40)
    cfg.setdefault("detect_new_disclosures", True)
    return cfg


def fiscal_calendar(session: Session, company_id: int) -> FiscalCalendar:
    rows = session.execute(
        select(Filing.fiscal_year, Filing.report_date).where(
            Filing.company_id == company_id, Filing.form.in_(("10-K", "10-KT")), Filing.fiscal_year.isnot(None), Filing.report_date.isnot(None)
        )
    ).all()
    return FiscalCalendar({fy: rd for fy, rd in rows})


def fingerprint(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()


def _fy(f: Filing | None) -> str:
    return f"FY{f.fiscal_year}" if f and f.fiscal_year else "?"


def _money(v: float | None) -> str:
    if v is None:
        return "?"
    if v == 0:
        return "$0"
    a = abs(v)
    if a >= 1e9:
        return f"${v / 1e9:,.1f}B"
    if a >= 1e6:
        return f"${v / 1e6:,.1f}M"
    return f"{v:,.2f}"


def _fmt_value(n: dict) -> str:
    if n.get("unit_kind") in ("percent", "basis_points"):
        return n.get("raw") or f"{n['value']}"
    return _money(n.get("value"))


class RunContext:
    def __init__(self, session: Session, run: InvestigationRun):
        self.session = session
        self.run = run
        self.inv: Investigation = session.get(Investigation, run.investigation_id)
        self.topic: Topic = get_topic(self.inv.topic_key, self.inv.topic_query)
        from ..settings_store import engine_defaults

        self.cfg = default_config({**engine_defaults(session), **(self.inv.config or {})})
        filings = [session.get(Filing, i) for i in (self.inv.filing_ids or [])]
        self.filings = sorted([f for f in filings if f and f.form in ANNUAL_FORMS], key=lambda f: (f.fiscal_year or 0, f.filing_date))
        self.cal = fiscal_calendar(session, self.inv.company_id)
        self.eight_ks = list(session.scalars(select(Filing).where(Filing.company_id == self.inv.company_id, Filing.form.like("8-K%"))))
        self.docs: dict[int, FilingDocument] = {}
        for f in self.filings:
            d = session.scalar(select(FilingDocument).where(FilingDocument.filing_id == f.id, FilingDocument.processed_version.isnot(None)))
            if d is not None:
                self.docs[f.id] = d
        self.drafts: list[Draft] = []
        self.counts: dict = {"comparisons": 0, "stable": 0, "suppressed": 0, "dropped_unverified": 0, "text_pairs": 0,
                             "omission_candidates_checked": 0, "moved_or_reworded": 0, "facts": {}}
        self.claim_cache: dict[int, Claim] = {}
        self.facts_by_later: dict[int, Draft] = {}
        self._sentences: dict[int, SentenceIndex] = {}

    def sentences(self, filing_id: int) -> SentenceIndex:
        """Sentence index of a filing's whole text, built once per run on first use."""
        if filing_id not in self._sentences:
            self._sentences[filing_id] = SentenceIndex(self.docs[filing_id].canonical_text or "")
        return self._sentences[filing_id]

    def progress(self, stage: str, **data):
        self.run.stage = stage
        self.run.progress = (self.run.progress or []) + [{"stage": stage, "at": datetime.now(timezone.utc).isoformat(), **data}]
        self.session.commit()

    def comparison(self, **kw) -> Comparison:
        c = Comparison(run_id=self.run.id, **kw)
        self.session.add(c)
        self.session.flush()
        # Commit at once: the flush took SQLite's write lock, and holding it through the rest of the text track (NLI
        # inference between comparisons) would make analysts' reviews wait or time out. Comparison rows are never
        # changed after this point, and a run that does not succeed has its comparisons removed by _discard_partial.
        # Findings are still written only in persist(), committed together with status "succeeded".
        self.session.commit()
        self.counts["comparisons"] += 1
        return c

    def section_of(self, doc: FilingDocument, offset: int | None) -> int | None:
        if offset is None:
            return None
        rows = self.session.execute(
            select(FilingSection.id, FilingSection.start_offset, FilingSection.end_offset).where(
                FilingSection.document_id == doc.id, FilingSection.start_offset <= offset, FilingSection.end_offset > offset)
        ).all()
        return min(rows, key=lambda r: r[2] - r[1])[0] if rows else None

    def claims_of(self, f: Filing) -> list[Claim]:
        cl = list(self.session.scalars(select(Claim).where(Claim.filing_id == f.id, Claim.pipeline_version == EXTRACTOR_VERSION)))
        for c in cl:
            self.claim_cache[c.id] = c
        return cl


def _checks_for(rc: RunContext, a: Filing, b: Filing, *, subject: str, earlier_text=None, later_text=None, concept=None,
                direction=None, delta=None, pa=None, pb=None, later_facts=None) -> list[dict]:
    ci = ContextInput(
        earlier=a, later=b, later_claims=rc.claims_of(b), subject_terms=subject_terms_for(subject, rc.topic.keywords if concept is None else ()),
        earlier_text=earlier_text, later_text=later_text, concept=concept, direction=direction, delta=delta, period_a=pa, period_b=pb,
        later_facts=later_facts or [], filings_between=between(rc.eight_ks, a.filing_date, b.filing_date),
    )
    return run_checks(ci)


# --- XBRL track --------------------------------------------------------------------------------


SPLIT_CONCEPT_SUFFIX = "StockSplitConversionRatio1"


def split_ratio(session: Session, filings: list[Filing]) -> float | None:
    """The stock split ratio a filer tagged in XBRL (us-gaap StockholdersEquityNoteStockSplitConversionRatio1) in any of
    the given filings; None when none is tagged. A difference by exactly this factor is then a split, not a restatement."""
    ids = [f.id for f in filings]
    if not ids:
        return None
    vals = session.scalars(select(FinancialFact.value_float).where(FinancialFact.filing_id.in_(ids),
                                                                     FinancialFact.concept.like(f"%{SPLIT_CONCEPT_SUFFIX}"))).all()
    ratios = [v for v in vals if v and v > 1]
    return max(ratios) if ratios else None


def facts_track(rc: RunContext) -> None:
    concepts = rc.topic.concepts
    if not concepts:
        return
    facts = load_facts(rc.session, rc.filings, concepts)
    by_id = {f.id: f for f in rc.filings}
    rc.counts["facts"]["loaded"] = sum(len(v) for v in facts.values())
    # Same-period (restatement-type) differences across every filing in range.
    sp, sp_stats = same_period_checks(rc.filings, facts, dimensions=True)
    rc.counts["facts"]["same_period"] = sp_stats
    for fc in sp:
        a, b = by_id[fc.earlier.filing_id], by_id[fc.later.filing_id]
        later_filings = [f for f in rc.filings if a.filing_date < f.filing_date <= b.filing_date]
        fc.detectors = explanation_detectors(fc, b, between(rc.eight_ks, a.filing_date, b.filing_date),
                                             split_ratio(rc.session, later_filings))
        dec = C.classify_fact_same_period(fc.detectors)
        _fact_draft(rc, fc, a, b, dec, facts)
    # Consecutive-period changes for each pair.
    for a, b in zip(rc.filings, rc.filings[1:]):
        cc, stats = consecutive_checks(a, b, facts, threshold=rc.cfg["change_threshold"])
        rc.counts["facts"][f"consecutive_{a.id}_{b.id}"] = stats
        for fc in cc:
            dec = C.classify_fact_consecutive(fc.comparison["relative_change"])
            _fact_draft(rc, fc, a, b, dec, facts)


def _fact_draft(rc: RunContext, fc: FactComparison, a: Filing, b: Filing, dec: C.Decision, facts) -> None:
    pa, pb = from_fact(fc.earlier.start, fc.earlier.end), from_fact(fc.later.start, fc.later.end)
    cmp_row = rc.comparison(kind="fact_pair", earlier_fact_id=fc.earlier.id, later_fact_id=fc.later.id, earlier_fiscal_year=a.fiscal_year,
                            later_fiscal_year=b.fiscal_year, subject=fc.concept, alignment_score=1.0,
                            components={"check": fc.check, "dims": fc.dims_key, "detectors": fc.detectors},
                            temporal_relation="same" if fc.check == "same_period" else "different",
                            numeric=fc.comparison, semantic={}, outcome=dec.outcome, outcome_reason="; ".join(dec.reasons))
    if dec.outcome == "suppressed":
        rc.counts["suppressed"] += 1
    name = fc.concept.split(":")[-1]
    label = concept_label(fc.concept)
    delta = fc.comparison["difference"]
    checks = _checks_for(rc, a, b, subject=_concept_words(name), concept=fc.concept, direction=fc.comparison["direction"],
                         delta=delta, pa=pa, pb=pb, later_facts=facts.get(b.id, []))
    rel = fc.comparison["relative_change"]
    if dec.category == C.MATERIAL_CHANGE:
        title = f"{label}: {_money(fc.earlier.value)} to {_money(fc.later.value)}, {'up' if delta > 0 else 'down'} {abs(rel) * 100:.1f}% ({_fy(a)} to {_fy(b)})"
    elif dec.category == C.NUMERICAL_INCONSISTENCY:
        title = f"{label} for {pb.label()} reported differently by two filings"
    else:
        title = f"{label} for {pb.label()}: values not comparable"
    dims = f" [{fc.dims_key}]" if fc.dims_key else ""
    expl = _fact_explanation(dec.category, fc, a, b, pa, pb, checks) + dims
    strength = min(1.0, abs(rel or 0) / (rc.cfg["change_threshold"] * 4)) if dec.category == C.MATERIAL_CHANGE else \
        min(1.0, abs(delta) / max(fc.comparison["tolerance"] * 20, 1.0))
    d = Draft(dec.category, dec.outcome, label, title, expl, a, b, earlier_fact_id=fc.earlier.id, later_fact_id=fc.later.id,
              earlier_period=pa.as_dict(), later_period=pb.as_dict(), reasons=dec.reasons, checks=checks,
              numeric={"concept": fc.concept, "unit": fc.unit, "dims": fc.dims_key, "check": fc.check, **fc.comparison,
                       "earlier_source": fc.earlier.source, "later_source": fc.later.source,
                       "earlier_decimals": fc.earlier.decimals, "later_decimals": fc.later.decimals},
              strength=strength, comparison_id=cmp_row.id, numeric_source=True,
              fingerprint_parts=(dec.category, a.accession_number, b.accession_number, fc.concept, fc.unit,
                                 pb.as_dict()["start"], pb.as_dict()["end"], fc.dims_key))
    da, db = rc.docs.get(a.id), rc.docs.get(b.id)
    d.evidence.append(fact_evidence("earlier", fc.earlier, da, a, rc.section_of(da, fc.earlier.start_offset) if da else None,
                                    f"{a.form} {_fy(a)}: {fc.concept} = {_money(fc.earlier.value)}"))
    d.evidence.append(fact_evidence("later", fc.later, db, b, rc.section_of(db, fc.later.start_offset) if db else None,
                                    f"{b.form} {_fy(b)}: {fc.concept} = {_money(fc.later.value)}"))
    rc.drafts.append(d)
    rc.facts_by_later[fc.later.id] = d


def _concept_words(name: str) -> str:
    import re

    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower()


def _fact_explanation(cat, fc, a, b, pa, pb, checks) -> str:
    found = [c for c in checks if c["found"]]
    ctx = (" Context found: " + "; ".join(f"{c['label']}: {c['note']}" for c in found) + ".") if found else \
        " No explanation was found in the retrieved filing text or XBRL facts."
    if cat == C.MATERIAL_CHANGE:
        return (f"The {a.form} for {_fy(a)} reports {_money(fc.earlier.value)} and the {b.form} for {_fy(b)} reports {_money(fc.later.value)} "
                f"for the corresponding current period. This is a change between years, not a contradiction.{ctx}")
    if cat == C.NUMERICAL_INCONSISTENCY:
        return (f"Both filings report {fc.concept} for {pb.label()}: {_money(fc.earlier.value)} in the {a.form} for {_fy(a)} and "
                f"{_money(fc.later.value)} in the {b.form} for {_fy(b)}. The difference of {_money(fc.comparison['difference'])} exceeds the "
                f"rounding tolerance of {_money(fc.comparison['tolerance'])}. This is a candidate for review: it may reflect a restatement, "
                f"reclassification or presentation change.{ctx}")
    return f"The two values are not comparable: {'; '.join(d['reason'] for d in fc.detectors)}."


# --- Text track --------------------------------------------------------------------------------


def text_track(rc: RunContext) -> None:
    topic = rc.topic
    if not topic.query:
        return
    hits: dict[int, list] = {}
    for f in rc.filings:
        h, trace = search_topic(rc.session, f, topic, k=rc.cfg["top_k"])
        hits[f.id] = h
        if not h:
            d = Draft(C.INSUFFICIENT_EVIDENCE, "finding", topic.label, f"No {topic.label.lower()} statements found in the {f.form} for {_fy(f)}",
                      f"Hybrid retrieval found no statement on this topic above the relevance floor in the {f.form} for {_fy(f)}. "
                      f"Searched {trace.get('claims_searched', 0)} claims (semantic: {trace.get('dense')}; keyword hits: {trace.get('bm25_hits', 0)}). "
                      "No conclusion can be drawn for this year.", None, f, later_period={"label": _fy(f)}, reasons=["Topic not present in this filing"],
                      alignment={"retrieval_trace": trace}, strength=0.3, alignment_score=0.0,
                      fingerprint_parts=(C.INSUFFICIENT_EVIDENCE, topic.key, f.accession_number))
            rc.drafts.append(d)
    for a, b in zip(rc.filings, rc.filings[1:]):
        ca = [rc.session.get(Claim, h.claim_id) for h in hits[a.id]]
        cb = [rc.session.get(Claim, h.claim_id) for h in hits[b.id]]
        if not ca or not cb:
            continue
        vecs = claim_vectors(rc.session, [c.id for c in ca + cb])
        als, ua, ub = align(ca, cb, vecs, threshold=rc.cfg["align_threshold"])
        for al in als:
            if _weak(al):
                # Not a counterpart: each statement goes through the filing-wide search like any unmatched one.
                rc.counts["weak_alignments_released"] = rc.counts.get("weak_alignments_released", 0) + 1
                ua.append(rc.session.get(Claim, al.earlier_id))
                ub.append(rc.session.get(Claim, al.later_id))
                continue
            _text_pair(rc, a, b, rc.session.get(Claim, al.earlier_id), rc.session.get(Claim, al.later_id), al)
        for c in ua:
            _unmatched(rc, a, b, c, vecs.get(c.id), earlier_side=True)
        if rc.cfg["detect_new_disclosures"]:
            for c in ub:
                _unmatched(rc, a, b, c, vecs.get(c.id), earlier_side=False)


@dataclass
class _Found:
    """Alignment record for a counterpart found by the filing-wide search (same fields _text_pair reads)."""
    identical: bool
    ambiguous: bool
    score: float
    components: dict
    alternatives: list


def _weak(al) -> bool:
    """An alignment whose statements only share a topic: low meaning similarity, or ambiguous and not clearly the same."""
    d = (al.components or {}).get("dense")
    if al.identical or d is None or (al.components or {}).get("dense_missing"):
        return False
    return d < WEAK_DENSE or (al.ambiguous and d < COUNTERPART_DENSE)


def _text_pair(rc: RunContext, a: Filing, b: Filing, ca: Claim, cb: Claim, al, *, figures_only: bool = False) -> int | None:
    """Compare two aligned statements and record the comparison. With figures_only (a counterpart found by the
    filing-wide search), nothing is recorded unless the figures show a change or an inconsistency: the statement
    already counts as moved or reworded, and only a figure that moved with it needs a finding. Returns the
    comparison id when one was recorded."""
    pa, pb = claim_periods(ca, cb, rc.cal, a.report_date, b.report_date)
    rel = relation(ca, cb, pa, pb, rc.cal)
    pairing = pair_numbers(ca.numbers or [], cb.numbers or [], rc.cal, a.report_date, b.report_date,
                           a_text=ca.text, b_text=cb.text, a_base=ca.start_offset, b_base=cb.start_offset)
    use_nli = bool(rc.cfg["use_nli"])
    sem = compare_text(ca.text, cb.text, ca.modality, cb.modality, use_nli=use_nli, run_nli=allows_contradiction(rel) and not al.identical,
                       earlier_end=pa.end)
    dec = C.classify_text_pair(identical=al.identical, ambiguous=al.ambiguous, a_modality=ca.modality, b_modality=cb.modality,
                               a_scope=ca.scope, b_scope=cb.scope, relation=rel, pairing=pairing, semantic=sem,
                               threshold=rc.cfg["change_threshold"], use_nli=use_nli, a_has_numbers=bool(ca.numbers), b_has_numbers=bool(cb.numbers),
                               point_threshold=rc.cfg["point_threshold"])
    if figures_only and dec.category not in (C.MATERIAL_CHANGE, C.NUMERICAL_INCONSISTENCY):
        return None
    rc.counts["text_pairs"] += 1
    if figures_only:
        rc.counts["moved_with_changed_figures"] = rc.counts.get("moved_with_changed_figures", 0) + 1
    # Rules-only decision recorded next to the NLI-assisted one, for the Phase 13 ablation.
    rules_only = C.classify_text_pair(identical=al.identical, ambiguous=al.ambiguous, a_modality=ca.modality, b_modality=cb.modality,
                                      a_scope=ca.scope, b_scope=cb.scope, relation=rel, pairing=pairing, semantic=sem,
                                      threshold=rc.cfg["change_threshold"], use_nli=False, a_has_numbers=bool(ca.numbers), b_has_numbers=bool(cb.numbers),
                                      point_threshold=rc.cfg["point_threshold"])
    sem["rules_only_category"] = rules_only.category
    cmp_row = rc.comparison(kind="text_pair", earlier_claim_id=ca.id, later_claim_id=cb.id, earlier_fiscal_year=a.fiscal_year,
                            later_fiscal_year=b.fiscal_year, subject=cb.subject, alignment_score=al.score,
                            components={**al.components, "ambiguous": al.ambiguous, "alternatives": al.alternatives},
                            temporal_relation=rel, numeric=pairing.as_dict(), semantic=sem, outcome=dec.outcome,
                            outcome_reason="; ".join(dec.reasons))
    if dec.outcome == "stable":
        rc.counts["stable"] += 1
        return cmp_row.id
    if dec.outcome == "suppressed":
        rc.counts["suppressed"] += 1
    # A text change on a tagged figure is the same event as the XBRL change: attach instead of duplicating.
    fd = _matching_fact_draft(rc, dec) if dec.category in (C.MATERIAL_CHANGE, C.NUMERICAL_INCONSISTENCY) else None
    if fd is not None:
        later_fact = fd.later_fact_id
        da, db = rc.docs[a.id], rc.docs[b.id]
        for c, doc, filing in ((ca, da, a), (cb, db, b)):
            item = claim_evidence("context", c, doc, filing, label=f"Related statement, {_fy(filing)}")
            item.states_figures = True
            fd.evidence.append(item)
        cmp_row.outcome_reason += f"; attached to XBRL finding for fact {later_fact}"
        return cmp_row.id
    direction = None
    delta = None
    if dec.numeric:
        delta = dec.numeric.get("difference")
        direction = dec.numeric.get("direction")
    checks = _checks_for(rc, a, b, subject=cb.subject, earlier_text=ca.text, later_text=cb.text, direction=direction, delta=delta,
                         pa=pa, pb=pb, later_facts=_later_facts(rc, b) if direction else None)
    # The subject is what the deciding figure measures (in the filing's words), else the statement's own subject.
    subject = None
    if dec.numeric:
        subject = claim_figure_subject(cb, dec.numeric.get("later")) or claim_figure_subject(ca, dec.numeric.get("earlier"))
    if subject is None and dec.numeric and (dec.numeric.get("later") or {}).get("basis") == "current":
        subject = f"{sentence_case(display_subject(cb))}, current portion"
    subject = subject or display_subject(cb)
    title, expl = _text_title_expl(dec, subject, a, b, checks, sem)
    strength = _text_strength(dec, sem, rc.cfg["change_threshold"])
    hash_a, hash_b = _h(ca.text), _h(cb.text)
    # A figure carries its own period ("as of September 24, 2022") even inside a forward-looking sentence.
    e_period = dec.numeric.get("earlier_period") if dec.numeric else None
    l_period = dec.numeric.get("later_period") if dec.numeric else None
    d = Draft(dec.category, dec.outcome, subject, title, expl, a, b, ca, cb, earlier_period=e_period or pa.as_dict(),
              later_period=l_period or pb.as_dict(),
              reasons=dec.reasons, checks=checks, numeric=dec.numeric,
              alignment={"score": al.score, "components": al.components, "ambiguous": al.ambiguous, "alternatives": al.alternatives,
                         "temporal_relation": rel, "semantic": sem},
              strength=strength, alignment_score=al.score, comparison_id=cmp_row.id, numeric_source=bool(dec.numeric),
              fingerprint_parts=(dec.category, a.accession_number, b.accession_number, hash_a, hash_b))
    d.evidence.append(claim_evidence("earlier", ca, rc.docs[a.id], a, label=f"{a.form} {_fy(a)}, Item {ca.section_code}"))
    d.evidence.append(claim_evidence("later", cb, rc.docs[b.id], b, label=f"{b.form} {_fy(b)}, Item {cb.section_code}"))
    d.evidence += context_evidence(checks, rc.docs, {a.id: a, b.id: b}, rc.claim_cache)
    if al.ambiguous:
        for alt in al.alternatives[:2]:
            other_id = alt["later_id"] if alt["earlier_id"] == ca.id else alt["earlier_id"]
            oc = rc.session.get(Claim, other_id)
            of = a if oc.filing_id == a.id else b
            d.evidence.append(claim_evidence("context", oc, rc.docs[of.id], of, label=f"Alternative match (score {alt['score']:.2f})"))
    rc.drafts.append(d)
    return cmp_row.id


def _matching_fact_draft(rc: RunContext, dec: C.Decision) -> Draft | None:
    """The XBRL finding describing the same figures: linked fact, or both values reconcile within the text precision
    for the same period ends."""
    num = dec.numeric or {}
    e, l = num.get("earlier") or {}, num.get("later") or {}
    if l.get("fact_id") in rc.facts_by_later:
        return rc.facts_by_later[l["fact_id"]]
    if e.get("unit_kind") != "currency" or l.get("unit_kind") != "currency":
        return None
    pe, pl = (num.get("earlier_period") or {}).get("end"), (num.get("later_period") or {}).get("end")
    for d in rc.facts_by_later.values():
        if d.category != dec.category or d.earlier_period.get("end") != pe or d.later_period.get("end") != pl:
            continue
        ev, lv = d.numeric.get("earlier_value"), d.numeric.get("later_value")
        if ev is None or lv is None:
            continue
        te, tl = max(e.get("tolerance") or 0, d.numeric.get("tolerance") or 0), max(l.get("tolerance") or 0, d.numeric.get("tolerance") or 0)
        if abs(ev - e["value"]) <= te and abs(lv - l["value"]) <= tl:
            return d
    return None


def _later_facts(rc: RunContext, b: Filing):
    from .context import ISSUANCE_CONCEPTS, NET_CP_CONCEPTS, REPAYMENT_CONCEPTS

    return load_facts(rc.session, [b], REPAYMENT_CONCEPTS + ISSUANCE_CONCEPTS + NET_CP_CONCEPTS).get(b.id, [])


def _h(t: str) -> str:
    return hashlib.sha256(normalize_for_hash(t).encode()).hexdigest()[:16]


def _text_strength(dec: C.Decision, sem: dict, threshold: float) -> float:
    if dec.category == C.POTENTIAL_CONTRADICTION:
        c = (sem.get("nli") or {}).get("contradiction")
        return c if c is not None else 0.6
    if dec.numeric and dec.numeric.get("relative_change") is not None:
        if dec.category == C.NUMERICAL_INCONSISTENCY:
            tol = dec.numeric.get("tolerance") or 1
            return min(1.0, abs(dec.numeric["difference"]) / max(tol * 20, 1))
        return min(1.0, abs(dec.numeric["relative_change"]) / (threshold * 4))
    if dec.category == C.INSUFFICIENT_EVIDENCE:
        return 0.3
    return 0.5


def _is_rate(n: dict) -> bool:
    return n.get("unit_kind") in ("percent", "basis_points")


def _change_words(num: dict) -> str:
    """Rates move in percentage points; amounts change by a percentage of the earlier amount."""
    if _is_rate(num.get("earlier") or {}):
        pts = num["difference"] / (100.0 if (num.get("earlier") or {}).get("unit_kind") == "basis_points" else 1.0)
        return f"{'increased' if pts > 0 else 'decreased'} {abs(pts):.2f} percentage points"
    return f"{'increased' if num['difference'] > 0 else 'decreased'} {abs(num['relative_change']) * 100:.1f}%"


def _text_title_expl(dec: C.Decision, subject: str, a: Filing, b: Filing, checks: list[dict], sem: dict) -> tuple[str, str]:
    subj = sentence_case(subject)
    found = [c for c in checks if c["found"]]
    ctx = (" Possible context: " + "; ".join(f"{c['label']}: {c['note']}" for c in found) + ".") if found else \
        " No explanation was found in the retrieved text."
    cat = dec.category
    if cat == C.MATERIAL_CHANGE and dec.numeric:
        e, l = dec.numeric["earlier"], dec.numeric["later"]
        title = f"{subj}: {_fmt_value(e)} to {_fmt_value(l)} ({_fy(a)} to {_fy(b)})"
        expl = (f"The {a.form} for {_fy(a)} states {e['raw']} ({dec.numeric['earlier_period']['label']}); the {b.form} for {_fy(b)} states "
                f"{l['raw']} ({dec.numeric['later_period']['label']}). The figure {_change_words(dec.numeric)}. "
                f"This is a disclosure change between periods, not a contradiction.{ctx}")
    elif cat == C.MATERIAL_CHANGE:
        title = f"{subj}: statement changed ({_fy(a)} to {_fy(b)})"
        expl = f"The statement changed materially between the two filings: {'; '.join(dec.reasons)}. A change is not a contradiction.{ctx}"
    elif cat == C.NUMERICAL_INCONSISTENCY:
        e, l = dec.numeric["earlier"], dec.numeric["later"]
        title = f"{subj}: {_fmt_value(e)} vs {_fmt_value(l)} for the same period"
        expl = (f"Both filings state a figure for {dec.numeric['later_period']['label']}: {e['raw']} in the {a.form} for {_fy(a)} and "
                f"{l['raw']} in the {b.form} for {_fy(b)}, a difference beyond the stated precision. Candidate for review.{ctx}")
    elif cat == C.POTENTIAL_CONTRADICTION:
        title = f"{subj}: statements may conflict ({_fy(a)} vs {_fy(b)})"
        nli_part = f" The local NLI model scores the pair {sem['nli']['contradiction']:.2f} for contradiction." if sem.get("nli") else ""
        expl = (f"The two statements appear to disagree about a comparable period: {'; '.join(dec.reasons)}.{nli_part} "
                f"This is a potential contradiction for analyst review, not a conclusion.{ctx}")
    elif cat == C.NOT_COMPARABLE:
        title = f"{subj}: not comparable ({_fy(a)} vs {_fy(b)})"
        expl = f"The statements were aligned but cannot be compared: {'; '.join(dec.reasons)}."
    else:
        title = f"{subj}: insufficient evidence ({_fy(a)} vs {_fy(b)})"
        expl = f"No reasonable conclusion is supported: {'; '.join(dec.reasons)}."
    return title, expl


def _unmatched(rc: RunContext, a: Filing, b: Filing, c: Claim, vec, *, earlier_side: bool) -> None:
    """Filing-wide second search before an omission (earlier claim) or a new disclosure (later claim)."""
    rc.counts["omission_candidates_checked"] += 1
    other = b if earlier_side else a
    hits, trace = find_counterpart(rc.session, other, c, vec, k=3)
    best, best_score, best_comp = None, 0.0, {}
    vecs = claim_vectors(rc.session, [h.claim_id for h in hits] + [c.id])
    for h in hits:
        oc = rc.session.get(Claim, h.claim_id)
        s, comp = pair_score(c, oc, vecs.get(c.id), vecs.get(oc.id)) if earlier_side else pair_score(oc, c, vecs.get(oc.id), vecs.get(c.id))
        conflict = C.scope_conflict(c.scope or {}, oc.scope or {})
        if conflict:
            comp = {**comp, "scope_conflict": conflict}
            s = min(s, rc.cfg["align_threshold"] - 0.01)  # a statement about another instrument or segment is not a counterpart
        if s > best_score:
            best, best_score, best_comp = oc, s, comp
    best_dense = best_comp.get("dense", 1.0 if best_comp.get("identical_text") else 0.0)
    # Found: a close statement in meaning, or one over the alignment threshold that is more than a shared topic.
    found = best is not None and not best_comp.get("scope_conflict") and (
        best_dense >= COUNTERPART_DENSE or (best_score >= rc.cfg["align_threshold"] and best_dense >= WEAK_DENSE))
    # A statement whose figure reappears in a table row about the same subject moved into a table; it was not dropped.
    in_table = None if found else find_table_counterpart(rc.session, rc.docs[other.id], c, TABLE_VERSION)
    # A near-duplicate sentence that is not a claim (reworded out of the topic filter, or a table footnote) is not an absence.
    in_text = None if found or in_table else rc.sentences(other.id).best(c.text)
    kind = "omission" if earlier_side else "new_disclosure"
    # A counterpart found elsewhere is not an absence, but its figures may still have moved ("$5 million" one year,
    # "$17 million" the next in the reworded sentence): compare them as a pair.
    followup = None
    if found:
        ca, cb = (c, best) if earlier_side else (best, c)
        fa, fb = (a, b) if ca.filing_id == a.id else (b, a)
        al = _Found(identical=normalize_for_hash(ca.text) == normalize_for_hash(cb.text), ambiguous=False, score=best_score,
                    components={**best_comp, "found_by": "filing_wide_search"}, alternatives=[])
        followup = _text_pair(rc, fa, fb, ca, cb, al, figures_only=True)
    cmp_row = rc.comparison(kind=kind, earlier_claim_id=c.id if earlier_side else (best.id if best else None),
                            later_claim_id=(best.id if best else None) if earlier_side else c.id, earlier_fiscal_year=a.fiscal_year,
                            later_fiscal_year=b.fiscal_year, subject=c.subject, alignment_score=best_score,
                            components={"best_counterpart": best.id if best else None, "best_score": best_score, "best_components": best_comp,
                                        "search": trace, "table_counterpart": in_table.as_dict() if in_table else None,
                                        "text_counterpart": in_text.as_dict() if in_text else None,
                                        "followup_comparison_id": followup},
                            temporal_relation=None, numeric={}, semantic={},
                            outcome="stable" if found or in_table or in_text else "finding",
                            outcome_reason=(("Found elsewhere in the other filing (moved or reworded)" +
                                             (f"; its figures changed, compared as a pair in comparison {followup}" if followup else "")) if found else
                                            f"Found in a table of the other filing: row '{in_table.label}' carries {in_table.figure}" if in_table else
                                            f"Found as a near-identical sentence outside the topic's statements (word coverage {in_text.coverage:.2f})" if in_text else
                                            "No counterpart found filing-wide"))
    if found or in_table or in_text:
        rc.counts["moved_or_reworded"] += 1
        rc.counts["stable"] += 1
        if in_table:
            rc.counts["moved_to_table"] = rc.counts.get("moved_to_table", 0) + 1
        if in_text:
            rc.counts["found_in_text"] = rc.counts.get("found_in_text", 0) + 1
        return
    side_filing = a if earlier_side else b
    doc = rc.docs[side_filing.id]
    subject = excerpt(c.text)
    if earlier_side:
        checks = _checks_for(rc, a, b, subject=c.subject, earlier_text=c.text, later_text=None)
        title = f"{subject}: statement not found in the {b.form} for {_fy(b)}"
        found_ctx = [k for k in checks if k["found"]]
        expl = (f"This statement from the {a.form} for {_fy(a)} (Item {c.section_code}) has no counterpart in the {b.form} for {_fy(b)}: "
                f"neither the topic search nor a filing-wide search found a matching statement (best match score {best_score:.2f}). "
                f"{OMISSION_NOTE}" + ((" Possible context: " + "; ".join(f"{k['label']}: {k['note']}" for k in found_ctx) + ".") if found_ctx else ""))
        cat = C.OMISSION
        parts = (cat, a.accession_number, b.accession_number, _h(c.text))
        reasons = ["No counterpart found in the later filing"]
        strength = max(0.2, 1 - best_score)
        p = c.period or {}
        if p.get("kind") == "point" and p.get("resolved_from") == "explicit" and a.report_date and p.get("end") and \
                p["end"] < a.report_date.isoformat():
            reasons.append("Dated past event; later filings often condense procedural history")
            strength *= 0.6
        d = Draft(cat, "finding", subject, title, expl, a, b, earlier_claim=c, earlier_period={"label": _fy(a)}, later_period={"label": _fy(b)},
                  reasons=reasons, checks=checks,
                  alignment={"best_counterpart": best.id if best else None, "best_score": best_score, "best_components": best_comp},
                  strength=strength, alignment_score=0.0, comparison_id=cmp_row.id, fingerprint_parts=parts)
        d.evidence.append(claim_evidence("earlier", c, doc, a, label=f"{a.form} {_fy(a)}, Item {c.section_code}"))
    else:
        checks = _checks_for(rc, a, b, subject=c.subject, earlier_text=None, later_text=c.text)
        title = f"{subject}: new statement in the {b.form} for {_fy(b)}"
        expl = (f"This statement in the {b.form} for {_fy(b)} (Item {c.section_code}) has no counterpart in the {a.form} for {_fy(a)} "
                f"(best match score {best_score:.2f}). A new disclosure is a change, not a contradiction.")
        cat = C.MATERIAL_CHANGE
        parts = (cat, "new", a.accession_number, b.accession_number, _h(c.text))
        d = Draft(cat, "finding", subject, title, expl, a, b, later_claim=c, earlier_period={"label": _fy(a)}, later_period={"label": _fy(b)},
                  reasons=["New disclosure: no counterpart in the earlier filing"], checks=checks,
                  alignment={"best_counterpart": best.id if best else None, "best_score": best_score, "new_disclosure": True},
                  strength=max(0.2, 1 - best_score) * 0.8, alignment_score=0.0, comparison_id=cmp_row.id, fingerprint_parts=parts)
        d.evidence.append(claim_evidence("later", c, doc, b, label=f"{b.form} {_fy(b)}, Item {c.section_code}"))
    if best is not None:
        of = b if earlier_side else a
        d.evidence.append(claim_evidence("context", best, rc.docs[of.id], of, label=f"Closest statement found (score {best_score:.2f}, below match threshold)"))
    rc.drafts.append(d)


# --- Persist ------------------------------------------------------------------------------------


def _coverage_for(d: Draft) -> tuple[list[dict], float]:
    roles = {e.role: e for e in d.evidence if e.role in ("earlier", "later")}
    items: dict[str, bool] = {}
    if d.category in (C.OMISSION,):
        items["earlier_passage_verified"] = bool(roles.get("earlier") and roles["earlier"].verified)
        items["filing_wide_search_performed"] = True
    elif d.category == C.INSUFFICIENT_EVIDENCE and not roles:
        items["retrieval_trace_recorded"] = bool(d.alignment.get("retrieval_trace"))
    elif d.alignment.get("new_disclosure"):
        items["later_passage_verified"] = bool(roles.get("later") and roles["later"].verified)
        items["filing_wide_search_performed"] = True
    else:
        items["earlier_passage_verified"] = bool(roles.get("earlier") and roles["earlier"].verified)
        items["later_passage_verified"] = bool(roles.get("later") and roles["later"].verified)
    items["both_filings_linked"] = bool(d.earlier and d.later)
    items["periods_known"] = bool(d.earlier_period.get("end") or d.earlier_period.get("label")) and bool(d.later_period.get("end") or d.later_period.get("label"))
    if d.category in (C.NUMERICAL_INCONSISTENCY,) or (d.category == C.MATERIAL_CHANGE and d.numeric_source):
        items["numeric_source_present"] = d.numeric_source
    items["context_checks_performed"] = bool(d.checks) and all(c.get("performed") for c in d.checks)
    return coverage(items)


def _abstain_without_text(d: Draft) -> None:
    """Figures from XBRL data that have no location in either filing's text (company facts, hidden facts) cannot be
    shown as verbatim evidence, so the candidate is kept for the analyst but as insufficient evidence."""
    sides = [e for e in d.evidence if e.role in ("earlier", "later")]
    located = [e for e in d.evidence if e.verified and e.end > e.start and (e.role in ("earlier", "later") or e.states_figures)]
    if d.category in (C.NUMERICAL_INCONSISTENCY, C.MATERIAL_CHANGE) and sides and not located \
            and all(e.end <= e.start for e in sides):
        d.reasons = ["The figures come from XBRL data with no location in either filing's text; locate them in the "
                     "filings before relying on this comparison"] + list(d.reasons)
        d.category = C.INSUFFICIENT_EVIDENCE


def _required_verified(d: Draft) -> bool:
    for e in d.evidence:
        if e.role in ("earlier", "later") and not e.verified and e.end > e.start:
            return False  # a quote with a location that does not re-slice: drop
    return True


def persist(rc: RunContext) -> list[Finding]:
    s = rc.session
    # Take the database write lock before reading earlier decisions: a review committing concurrently then either
    # lands before this read (and is carried over) or waits until this run commits (and the review service resolves
    # it to this run's finding). Without this, a review could commit between the read and the first write and be lost.
    rc.run.stage = "persisting"
    # The same row lock review.apply takes first (SQLite: the database write lock; PostgreSQL: this row), held until
    # the run commits.
    s.execute(text("UPDATE investigations SET archived_at = archived_at WHERE id = :id"), {"id": rc.inv.id})
    s.flush()
    # Latest decision per fingerprint across every earlier succeeded run, so a finding absent from one run and back
    # in a later one keeps its review status and display number.
    prev: dict[str, Finding] = {}
    prev_run_no: dict[str, int] = {}
    rows = s.execute(select(Finding, InvestigationRun.run_number).join(InvestigationRun, Finding.run_id == InvestigationRun.id)
                     .where(Finding.investigation_id == rc.inv.id, Finding.run_id != rc.run.id, InvestigationRun.status == "succeeded")
                     .order_by(InvestigationRun.run_number))
    for old_f, run_no in rows:
        prev[old_f.fingerprint], prev_run_no[old_f.fingerprint] = old_f, run_no
    next_seq = (s.scalar(select(func.max(Finding.seq)).where(Finding.investigation_id == rc.inv.id)) or 0) + 1
    seen: set[str] = set()
    out = []
    for d in rc.drafts:
        fp = fingerprint(*d.fingerprint_parts)
        if fp in seen:
            continue
        if not _required_verified(d):
            rc.counts["dropped_unverified"] += 1
            log(logger, logging.WARNING, "candidate dropped: evidence did not verify", title=d.title)
            continue
        _abstain_without_text(d)
        seen.add(fp)
        cov_rows, cov_ratio = _coverage_for(d)
        explained = any(c["found"] for c in d.checks if c["check"] not in ("risk_exposure_change", "period_differences"))
        strength = d.strength * (0.7 if explained and d.category in (C.NUMERICAL_INCONSISTENCY, C.POTENTIAL_CONTRADICTION) else 1.0)
        comps = {"alignment": d.alignment_score, "strength": round(strength, 3), "coverage": cov_ratio, "explained": explained}
        label, score = signal(comps)
        before = prev.get(fp)
        seq = before.seq if before is not None else next_seq
        if before is None:
            next_seq += 1
        reasons = [{"source": "rule", "text": r} for r in d.reasons] + [
            {"source": "context_check", "check": c["check"], "label": c["label"], "text": c["note"]} for c in d.checks if c["found"]]
        f = Finding(run_id=rc.run.id, investigation_id=rc.inv.id, company_id=rc.inv.company_id, comparison_id=d.comparison_id, seq=seq,
                    category=d.category, topic=rc.topic.key if not rc.topic.custom else "custom", subject=d.subject[:300], title=d.title[:400],
                    earlier_filing_id=d.earlier.id if d.earlier else None, later_filing_id=d.later.id if d.later else None,
                    earlier_claim_id=d.earlier_claim.id if d.earlier_claim else None, later_claim_id=d.later_claim.id if d.later_claim else None,
                    earlier_fact_id=d.earlier_fact_id, later_fact_id=d.later_fact_id, earlier_period=d.earlier_period, later_period=d.later_period,
                    explanation=d.explanation, explanation_source="rules", contextual_reasons=reasons, checks=d.checks,
                    numeric_comparison=d.numeric or {}, alignment=d.alignment, signal=label, signal_score=score, signal_components=comps,
                    evidence_coverage=cov_rows, coverage_ratio=cov_ratio,
                    status="unreviewed",  # system output is never a decision; suppressed (Not Comparable) items are filtered in the UI
                    fingerprint=fp, llm=None)
        s.add(f)
        s.flush()
        for e in d.evidence:
            s.add(FindingEvidence(finding_id=f.id, role=e.role, filing_id=e.filing_id, document_id=e.document_id, section_id=e.section_id,
                                  start_offset=e.start, end_offset=e.end, quote=e.quote, highlights=e.highlights, label=e.label,
                                  verified=e.verified, source_url=e.source_url))
        if before is not None and before.status != "unreviewed":
            f.status = before.status
            s.add(ReviewEvent(finding_id=f.id, action="carry_over", previous_status="unreviewed", new_status=before.status,
                              note=f"Carried over from F-{before.seq:04d} in run {prev_run_no[fp]}", actor="system"))
        out.append(f)
    s.flush()
    return out


RERUNNABLE = ("queued", "running", "failed")


def execute_run(session: Session, run: InvestigationRun) -> dict:
    """Execute a run once. A succeeded run is never executed again (its stored counts are returned); a run left
    running or failed by an earlier attempt is cleaned of partial rows and executed from the start."""
    if run.status == "succeeded":
        return run.counts or {}
    if run.status not in RERUNNABLE:
        raise ValueError(f"Run {run.id} is {run.status} and cannot be executed")
    if run.status in ("running", "failed"):
        _discard_partial(session, run)
    run.status, run.started_at, run.error, run.progress = "running", datetime.now(timezone.utc), None, []
    session.commit()
    rc = RunContext(session, run)
    run.config_snapshot = {**rc.cfg, "topic": rc.topic.as_dict(), "filing_ids": [f.id for f in rc.filings]}
    if len(rc.filings) < 2:
        raise ValueError("An investigation needs at least two annual filings in range")
    missing = [f.accession_number for f in rc.filings if f.id not in rc.docs]
    if missing:
        raise ValueError(f"Filings not processed yet: {', '.join(missing)}")
    rc.progress("facts_track")
    facts_track(rc)
    rc.progress("text_track")
    text_track(rc)
    rc.progress("verify_and_persist", drafts=len(rc.drafts))
    findings = persist(rc)
    by_cat: dict[str, int] = {}
    for f in findings:
        by_cat[f.category] = by_cat.get(f.category, 0) + 1
    rc.counts["findings"] = len(findings)
    rc.counts["by_category"] = by_cat
    run.counts = rc.counts
    run.status, run.stage, run.finished_at = "succeeded", "done", datetime.now(timezone.utc)
    session.commit()
    log(logger, logging.INFO, "investigation run finished", run_id=run.id, findings=len(findings), by_category=by_cat)
    return rc.counts


def _discard_partial(session: Session, run: InvestigationRun) -> None:
    # Findings are committed only together with status "succeeded", so a run that did not succeed has none that an
    # analyst could have seen; comparisons are committed per stage and are removed here.
    from sqlalchemy import delete

    # Deleting the findings cascades to their evidence and carry-over events (the append-only trigger allows an
    # event delete only once its finding is gone).
    session.execute(delete(Finding).where(Finding.run_id == run.id))
    session.execute(delete(Comparison).where(Comparison.run_id == run.id))
    session.flush()


def start_run(session: Session, inv: Investigation) -> InvestigationRun:
    n = (session.scalar(select(func.max(InvestigationRun.run_number)).where(InvestigationRun.investigation_id == inv.id)) or 0) + 1
    run = InvestigationRun(investigation_id=inv.id, run_number=n, status="queued")
    session.add(run)
    session.flush()
    return run
