"""Contradiction engine: period logic, number pairing, rules per category, context checks, and a
synthetic end-to-end run (hand-built filings, claims through the real extractor, fake vectors; no model load)."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from app.claims.extractor import EXTRACTOR_VERSION, build_claim, text_hash
from app.engine import classifier as C
from app.engine.context import ContextInput, check_debt_repayment, run_checks
from app.engine.numeric import FactComparison, FactRow, compare_values, explanation_detectors, pair_numbers
from app.engine.periods import FiscalCalendar, Period, from_claim_period, same_period
from app.engine.run import execute_run, start_run
from app.engine.semantic import compare_text
from app.engine.temporal_relation import relation
from app.models import (
    Claim, ClaimEmbedding, Company, EvidencePassage, Filing, FilingDocument, FilingSection, FinancialFact, Finding, Investigation, ReviewEvent,
)
from app.retrieval import hybrid
from app.retrieval.embeddings import model_name, to_blob

CAL = FiscalCalendar({2023: date(2023, 9, 30), 2024: date(2024, 9, 28)})
E23, E24 = date(2023, 9, 30), date(2024, 9, 28)
SEC = SimpleNamespace(id=1, item_code="7", confidence=0.95)
SEC1A = SimpleNamespace(id=2, item_code="1A", confidence=0.95)


def claim_ns(text, fy, period_end, sec=SEC):
    d = build_claim(text, 0, len(text), sec, (0, len(text)), filing_fy=fy, period_end=period_end, fact_spans=[])
    assert d is not None, text
    return SimpleNamespace(text=text, modality=d.modality, period=d.period, numbers=d.numbers, scope=d.scope, subject=d.subject)


# --- periods and temporal relation ----------------------------------------------------------------


def test_fiscal_year_resolves_to_company_calendar():
    p = from_claim_period({"kind": "fiscal_year", "fiscal_year": 2024}, CAL, E24)
    assert p.kind == "duration" and p.start == date(2023, 10, 1) and p.end == E24 and not p.approx
    xbrl = Period("duration", start=date(2023, 10, 1), end=E24)
    assert same_period(p, xbrl)
    est = from_claim_period({"kind": "fiscal_year", "fiscal_year": 2022}, CAL, E24)
    assert est.approx and est.end == date(2022, 9, 30)
    assert same_period(est, Period("duration", start=date(2021, 9, 26), end=date(2022, 9, 24)))  # 52/53-week shift
    assert not same_period(Period("instant", end=E24), xbrl)  # instant vs duration never the same


def test_relation_rules():
    fact23 = claim_ns("In June 2023, the Company experienced a material cybersecurity incident.", 2023, E23)
    never24 = claim_ns("The Company has never experienced a material cybersecurity incident.", 2024, E24)
    pa = from_claim_period(fact23.period, CAL, E23)
    pb = from_claim_period(never24.period, CAL, E24)
    assert relation(fact23, never24, pa, pb, CAL) == "b_spans_a"
    cond = claim_ns("If the Company experiences a cybersecurity incident, it could incur losses.", 2024, E24, SEC1A)
    assert relation(fact23, cond, pa, from_claim_period(cond.period, CAL, E24), CAL) == "conditional"
    exp = claim_ns("The Company expects to repay $5.0 billion of term debt in 2024.", 2023, E23)
    out = claim_ns("During 2024, the Company repaid $3.0 billion of term debt.", 2024, E24)
    assert relation(exp, out, from_claim_period(exp.period, CAL, E23), from_claim_period(out.period, CAL, E24), CAL) == "expectation_outcome"


# --- numbers -----------------------------------------------------------------------------------


DEBT23 = ("As of September 30, 2023, the Company had outstanding fixed-rate notes with varying maturities for an aggregate principal "
          "amount of $106.6 billion, with $9.9 billion payable within 12 months.")
DEBT24 = ("As of September 28, 2024, the Company had outstanding fixed-rate notes with varying maturities for an aggregate principal "
          "amount of $97.3 billion, with $10.9 billion payable within 12 months.")


def test_pairing_respects_basis_and_period():
    a, b = claim_ns(DEBT23, 2023, E23), claim_ns(DEBT24, 2024, E24)
    assert [n["basis"] for n in a.numbers] == ["principal", "current"]
    pr = pair_numbers(a.numbers, b.numbers, CAL, E23, E24)
    by_basis = {p.earlier["basis"]: p for p in pr.pairs}
    assert set(by_basis) == {"principal", "current"} and all(p.relation == "change" for p in pr.pairs)
    assert by_basis["principal"].comparison["earlier_value"] == 106.6e9 and by_basis["principal"].comparison["later_value"] == 97.3e9


def test_principal_vs_carrying_same_date_is_never_numerical_inconsistency():
    a = claim_ns("As of September 28, 2024, the aggregate principal amount of the Notes was $97.3 billion.", 2024, E24)
    b = claim_ns("As of September 28, 2024, the carrying amount of the Notes was $96.7 billion.", 2024, E24)
    pr = pair_numbers(a.numbers, b.numbers, CAL, E24, E24)
    assert pr.pairs == [] and pr.not_comparable
    dec = _classify(a, b, pr, relation_="same")
    assert dec.category == C.NOT_COMPARABLE and dec.category != C.NUMERICAL_INCONSISTENCY


def test_respectively_gives_restatement_check_and_change():
    a = claim_ns("As of September 30, 2023 and September 24, 2022, the Company had $6.0 billion and $10.0 billion of commercial paper outstanding, respectively.", 2023, E23)
    b = claim_ns("As of September 28, 2024 and September 30, 2023, the Company had $10.0 billion and $6.0 billion of commercial paper outstanding, respectively.", 2024, E24)
    pr = pair_numbers(a.numbers, b.numbers, CAL, E23, E24)
    same = [p for p in pr.pairs if p.relation == "same_period"]
    change = [p for p in pr.pairs if p.relation == "change"]
    assert len(same) == 1 and same[0].comparison["within_tolerance"] and same[0].earlier_period.end == E23
    assert len(change) == 1 and change[0].earlier["value"] == 6.0e9 and change[0].later["value"] == 10.0e9


def _classify(a, b, pr, relation_="different", sem=None, identical=False, ambiguous=False, use_nli=False):
    return C.classify_text_pair(identical=identical, ambiguous=ambiguous, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                                b_scope=b.scope, relation=relation_, pairing=pr,
                                semantic=sem or compare_text(a.text, b.text, a.modality, b.modality, use_nli=False, run_nli=False),
                                threshold=0.05, use_nli=use_nli, a_has_numbers=bool(a.numbers), b_has_numbers=bool(b.numbers))


# --- one test per category -------------------------------------------------------------------------


def test_category_material_change_for_debt_decrease():
    a, b = claim_ns(DEBT23, 2023, E23), claim_ns(DEBT24, 2024, E24)
    dec = _classify(a, b, pair_numbers(a.numbers, b.numbers, CAL, E23, E24))
    assert dec.category == C.MATERIAL_CHANGE and dec.numeric["earlier"]["basis"] == "principal"
    assert dec.category != C.POTENTIAL_CONTRADICTION


def test_category_numerical_inconsistency_same_period():
    a = claim_ns("As of September 30, 2023, the Company had $6.0 billion of commercial paper outstanding.", 2023, E23)
    b = claim_ns("As of September 30, 2023, the Company had $7.5 billion of commercial paper outstanding.", 2024, E24)
    pr = pair_numbers(a.numbers, b.numbers, CAL, E23, E24)
    dec = _classify(a, b, pr, relation_="same")
    assert dec.category == C.NUMERICAL_INCONSISTENCY


def test_rounding_is_not_an_inconsistency():
    assert compare_values(90.678e9, 0.5e6, 90.7e9, 50e6)["within_tolerance"]
    a = claim_ns("As of September 30, 2023, the Company had $6.0 billion of commercial paper outstanding.", 2023, E23)
    b = claim_ns("As of September 30, 2023, the Company had $6.04 billion of commercial paper outstanding.", 2024, E24)
    dec = _classify(a, b, pair_numbers(a.numbers, b.numbers, CAL, E23, E24), relation_="same")
    assert dec.category != C.NUMERICAL_INCONSISTENCY


def test_category_potential_contradiction_spanning_statement():
    a = claim_ns("In June 2023, the Company experienced a material cybersecurity incident.", 2023, E23)
    b = claim_ns("The Company has never experienced a material cybersecurity incident.", 2024, E24)
    dec = _classify(a, b, pair_numbers([], [], CAL, E23, E24), relation_="b_spans_a")
    assert dec.category == C.POTENTIAL_CONTRADICTION


def test_conditional_or_expectation_is_never_a_contradiction():
    a = claim_ns("In June 2023, the Company experienced a material cybersecurity incident.", 2023, E23)
    for t in ("If the Company never experiences an incident, costs could fall.", "The Company expects that it will never experience a material incident."):
        b = claim_ns(t, 2024, E24, SEC1A)
        pa, pb = from_claim_period(a.period, CAL, E23), from_claim_period(b.period, CAL, E24)
        rel = relation(a, b, pa, pb, CAL)
        sem = {"polarity_flip": True, "negation_parity_differs": True, "nli": {"contradiction": 0.99}, "nli_contradiction": True}
        dec = _classify(a, b, pair_numbers([], [], CAL, E23, E24), relation_=rel, sem=sem, use_nli=True)
        assert dec.category != C.POTENTIAL_CONTRADICTION, (t, rel)


def test_nli_alone_does_not_make_a_contradiction():
    a = claim_ns("The Company is subject to legal proceedings in the ordinary course of business.", 2023, E23)
    b = claim_ns("The Company is subject to legal proceedings and claims in various jurisdictions.", 2024, E24)
    sem = {"polarity_flip": False, "negation_parity_differs": False, "nli": {"contradiction": 0.95}, "nli_contradiction": True}
    assert _classify(a, b, pair_numbers([], [], CAL, E23, E24), relation_="same", sem=sem, use_nli=True).category is None


def test_category_insufficient_evidence_for_ambiguous_alignment():
    a, b = claim_ns(DEBT23, 2023, E23), claim_ns(DEBT24, 2024, E24)
    assert _classify(a, b, pair_numbers(a.numbers, b.numbers, CAL, E23, E24), ambiguous=True).category == C.INSUFFICIENT_EVIDENCE


def test_category_not_comparable_for_different_instruments():
    a = claim_ns("As of September 30, 2023, the Company had $6.0 billion of commercial paper outstanding.", 2023, E23)
    b = claim_ns("As of September 28, 2024, the Company had $10.0 billion of term debt outstanding.", 2024, E24)
    assert _classify(a, b, pair_numbers(a.numbers, b.numbers, CAL, E23, E24)).category == C.NOT_COMPARABLE


def test_identical_statement_is_stable():
    a = claim_ns(DEBT23, 2023, E23)
    dec = _classify(a, a, pair_numbers(a.numbers, a.numbers, CAL, E23, E23), identical=True)
    assert dec.outcome == "stable" and dec.category is None


# --- XBRL detectors ------------------------------------------------------------------------------


def fr(i, fid, concept, unit, value, end, start=None, tol=0.5e6):
    return FactRow(i, fid, concept, unit, value, tol, False, start, end, "", "inline", None, None, -6)


def test_stock_split_is_not_comparable():
    a = fr(1, 1, "us-gaap:EarningsPerShareBasic", "USD/shares", 12.0, E23)
    b = fr(2, 2, "us-gaap:EarningsPerShareBasic", "USD/shares", 3.0, E23)
    fc = FactComparison("same_period", a.concept, a.unit, "", a, b, compare_values(12.0, 0.005, 3.0, 0.005))
    det = explanation_detectors(fc, SimpleNamespace(form="10-K"), [], split_ratio=4.0)
    assert C.classify_fact_same_period(det).category == C.NOT_COMPARABLE


def test_sign_flip_is_kept_with_reason():
    a = fr(1, 1, "us-gaap:OtherNonoperatingIncomeExpense", "USD", 250e6, E23, date(2022, 9, 25))
    b = fr(2, 2, "us-gaap:OtherNonoperatingIncomeExpense", "USD", -250e6, E23, date(2022, 9, 25))
    fc = FactComparison("same_period", a.concept, a.unit, "", a, b, compare_values(a.value, a.tolerance, b.value, b.tolerance))
    det = explanation_detectors(fc, SimpleNamespace(form="10-K"), [], None)
    dec = C.classify_fact_same_period(det)
    assert dec.category == C.NUMERICAL_INCONSISTENCY
    assert any("Sign presentation" in r for r in dec.reasons) and any("Catch-all" in r for r in dec.reasons)


def _ci(direction, delta, facts):
    a = SimpleNamespace(id=1, report_date=E23, filing_date=date(2023, 11, 3), form="10-K")
    b = SimpleNamespace(id=2, report_date=E24, filing_date=date(2024, 11, 1), form="10-K")
    return ContextInput(earlier=a, later=b, later_claims=[], subject_terms=["debt"], concept="us-gaap:LongTermDebt",
                        direction=direction, delta=delta, later_facts=facts)


def test_r_eng_04_debt_100_to_70_is_possible_repayment():
    repay = fr(9, 2, "us-gaap:RepaymentsOfLongTermDebt", "USD", -30e6, E24, date(2023, 10, 1))
    res = check_debt_repayment(_ci("decrease", -30e6, [repay]))
    assert res["found"] and res["note"].startswith("Possible repayment") and "reconciles" in res["note"]
    none = check_debt_repayment(_ci("decrease", -30e6, []))
    assert not none["found"] and "No repayment" in none["note"]


def test_all_ten_checks_always_recorded():
    out = run_checks(_ci("decrease", -30e6, []))
    assert len(out) == 10 and all({"check", "performed", "found", "evidence", "note"} <= set(c) for c in out)


# --- synthetic end-to-end run -----------------------------------------------------------------------


from synthetic import DIM, _filing, build_scenario, vec  # noqa: E402


@pytest.fixture
def scenario(session, monkeypatch):
    return build_scenario(session, monkeypatch)


def test_synthetic_run_produces_expected_categories(session, scenario):
    run = start_run(session, scenario)
    session.commit()
    counts = execute_run(session, run)
    findings = session.query(Finding).filter_by(run_id=run.id).all()
    cats = {f.category for f in findings}
    assert C.MATERIAL_CHANGE in cats and C.POTENTIAL_CONTRADICTION in cats and C.OMISSION in cats, counts
    assert C.NUMERICAL_INCONSISTENCY not in cats
    change = next(f for f in findings if f.category == C.MATERIAL_CHANGE and f.later_fact_id)
    debt_check = next(c for c in change.checks if c["check"] == "debt_repayment")
    assert debt_check["found"] and debt_check["note"].startswith("Possible repayment")
    assert len(change.checks) == 10 and change.status == "unreviewed"
    assert all(e.verified for f in findings for e in f.evidence if e.role in ("earlier", "later") and e.end_offset > e.start_offset)
    omission = next(f for f in findings if f.category == C.OMISSION)
    assert "not proof of concealment" in omission.explanation and "credit facility" in omission.evidence[0].quote
    text_change = [f for f in findings if f.category == C.MATERIAL_CHANGE and f.later_claim_id]
    assert text_change == []  # the $100M -> $70M sentence is attached to the XBRL finding, not duplicated
    for f in findings:
        assert "fraud" not in (f.title + f.explanation).lower()


def test_rerun_keeps_fingerprints_and_carries_reviews(session, scenario):
    r1 = start_run(session, scenario)
    session.commit()
    execute_run(session, r1)
    f1 = session.query(Finding).filter_by(run_id=r1.id, category=C.POTENTIAL_CONTRADICTION).one()
    f1.status = "confirmed"
    session.commit()
    r2 = start_run(session, scenario)
    session.commit()
    execute_run(session, r2)
    f2 = session.query(Finding).filter_by(run_id=r2.id, fingerprint=f1.fingerprint).one()
    assert f2.seq == f1.seq and f2.status == "confirmed"
    ev = session.query(ReviewEvent).filter_by(finding_id=f2.id).one()
    assert ev.action == "carry_over" and ev.new_status == "confirmed"
    assert {f.fingerprint for f in session.query(Finding).filter_by(run_id=r1.id)} == {f.fingerprint for f in session.query(Finding).filter_by(run_id=r2.id)}


def test_rerun_and_later_reviews_leave_the_earlier_run_unchanged(session, scenario):
    """History is added to, never overwritten: a second run and a review posted against the first run's finding add
    rows, while the first run's findings and review events keep every value they had."""
    from app.models import InvestigationRun
    from app.review import service as review

    r1 = start_run(session, scenario)
    session.commit()
    execute_run(session, r1)
    f1 = session.query(Finding).filter_by(run_id=r1.id, category=C.POTENTIAL_CONTRADICTION).one()
    review.apply(session, f1.id, "status", new_status="confirmed", expected_status="unreviewed", note="first look")

    def findings(run_id):
        return sorted((f.id, f.seq, f.fingerprint, f.status, f.category, f.title, f.explanation)
                      for f in session.query(Finding).filter_by(run_id=run_id))

    def events(run_id):
        return sorted((e.id, e.finding_id, e.action, e.previous_status, e.new_status, e.note)
                      for e in session.query(ReviewEvent).join(Finding, Finding.id == ReviewEvent.finding_id).filter(Finding.run_id == run_id))

    before, events_before = findings(r1.id), events(r1.id)
    assert len(events_before) == 1
    r2 = start_run(session, scenario)
    session.commit()
    execute_run(session, r2)
    res = review.apply(session, f1.id, "status", new_status="rejected", expected_status="confirmed")
    assert res.resolved_to_latest and res.finding.run_id == r2.id
    session.expire_all()
    assert findings(r1.id) == before and events(r1.id) == events_before
    assert session.get(InvestigationRun, r1.id).status == "succeeded"
    assert [e.action for e in session.query(ReviewEvent).filter_by(finding_id=res.finding.id).order_by(ReviewEvent.id)] == ["carry_over", "status"]


def test_empty_topic_year_gives_insufficient_evidence(session, monkeypatch):
    monkeypatch.setattr(hybrid, "embed", lambda texts: np.vstack([vec(0, 0, 0, 0, 0, 0, 0, 1)] * len(texts)))
    co = Company(cik="0000000043", name="Quiet Co")
    session.add(co)
    session.flush()
    a = _filing(session, co, "0000000043-23-000001", 2023, date(2023, 11, 3), E23, [("Net sales increased due to higher volume.", vec(0, 1))])
    b = _filing(session, co, "0000000043-24-000001", 2024, date(2024, 11, 1), E24, [("Net sales decreased due to lower volume.", vec(0, 1))])
    inv = Investigation(company_id=co.id, title="Quiet", topic_key="cybersecurity", fiscal_year_from=2023, fiscal_year_to=2024,
                        filing_ids=[a.id, b.id], config={"use_nli": False})
    session.add(inv)
    session.commit()
    run = start_run(session, inv)
    session.commit()
    execute_run(session, run)
    fs = session.query(Finding).filter_by(run_id=run.id).all()
    assert len(fs) == 2 and {f.category for f in fs} == {C.INSUFFICIENT_EVIDENCE}
    assert all(f.alignment.get("retrieval_trace") for f in fs)


class QuotingProvider:  # FAKE LLM provider: quotes the first evidence block it is given; no network
    name = "fake"

    def __init__(self):
        self.calls = 0

    def complete_json(self, *, model, system, user, schema, limits, fallbacks):
        import json, re
        from app.llm.provider import CallResult

        self.calls += 1
        m = re.search(r'<filing_text_\w+ id="(E\d)"[^>]*>\n(.+)', user)
        body = {"summary": "The two filings describe this item differently; review the quoted text.", "contextual_factors": [],
                "quotes": [{"evidence_id": m.group(1), "text": m.group(2)[:40]}], "advisory_category": "material_change"}
        return CallResult(ok=True, text=json.dumps(body), model=model, input_tokens=500, output_tokens=80)


def test_llm_explanations_attach_to_persisted_findings(session, scenario):
    from app.config import Settings
    from app.llm.explain import explain_run
    from app.models import ModelUsage

    run = start_run(session, scenario)
    session.commit()
    execute_run(session, run)
    before = {f.id: (f.category, f.explanation, f.status) for f in session.query(Finding).filter_by(run_id=run.id)}
    prov = QuotingProvider()
    res = explain_run(session, run, prov, Settings(_env_file=None, llm_provider="anthropic", llm_max_calls_per_run=2))
    assert res["attempted"] == 2 and prov.calls == 2
    fs = session.query(Finding).filter_by(run_id=run.id).all()
    assert sum(1 for f in fs if f.llm and f.llm["status"] == "ok") == 2
    assert {f.id: (f.category, f.explanation, f.status) for f in fs} == before  # advisory only: nothing else changed
    assert session.query(ModelUsage).filter_by(run_id=run.id).count() == 2


def test_r_eng_05_every_finding_carries_the_15_fields(session, scenario):
    run = start_run(session, scenario)
    session.commit()
    execute_run(session, run)
    fs = session.query(Finding).filter_by(run_id=run.id).all()
    assert fs
    for f in fs:
        earlier_side = f.earlier_claim_id or f.earlier_fact_id
        later_side = f.later_claim_id or f.later_fact_id
        assert f.seq and f.company_id and f.topic and f.category in C.CATEGORIES          # id, company, topic, category
        assert earlier_side or later_side                                                   # earlier / later claim (one side may be absent)
        if f.category == C.OMISSION:
            assert earlier_side and not later_side
        assert f.earlier_period is not None and f.later_period is not None                 # reporting periods (JSON, may be {} for the absent side)
        assert f.evidence and all(e.quote for e in f.evidence)                              # supporting evidence
        assert f.explanation                                                                # explanation
        assert isinstance(f.contextual_reasons, list) and len(f.checks) == 10               # possible contextual reasons + checks performed
        assert isinstance(f.numeric_comparison, dict)                                       # numerical comparison ({} for text-only)
        assert f.signal in ("low", "medium", "high") and 0 <= f.signal_score <= 1          # confidence, as a heuristic signal
        assert f.evidence_coverage and 0 <= f.coverage_ratio <= 1                           # evidence coverage
        assert f.status == "unreviewed"                                                     # review status
        assert "probability" not in f.explanation.lower()


def test_run_handler_is_retry_safe(session, scenario, monkeypatch):
    from app.engine import run as R
    from app.jobs import handlers
    from app.models import Comparison, InvestigationRun

    run = start_run(session, scenario)
    session.commit()
    job = SimpleNamespace(payload={"run_id": run.id})
    real = R.persist

    def boom(rc):  # fail after comparisons were committed by progress()
        raise RuntimeError("simulated crash during persist")

    monkeypatch.setattr(R, "persist", boom)
    with pytest.raises(RuntimeError):
        handlers.run_investigation(session, job)
    session.expire_all()
    assert session.get(InvestigationRun, run.id).status == "failed"
    assert session.query(Comparison).filter_by(run_id=run.id).count() > 0  # partial rows left behind
    monkeypatch.setattr(R, "persist", real)
    first = handlers.run_investigation(session, job)  # the queue's retry
    session.expire_all()
    r = session.get(InvestigationRun, run.id)
    n_comp = session.query(Comparison).filter_by(run_id=run.id).count()
    assert r.status == "succeeded" and first["findings"] == session.query(Finding).filter_by(run_id=run.id).count()
    assert n_comp == r.counts["comparisons"]  # no duplicates from the failed attempt
    again = handlers.run_investigation(session, job)  # a duplicate delivery after success is a no-op
    assert again["already_succeeded"] and again["findings"] == first["findings"] and session.query(Comparison).filter_by(run_id=run.id).count() == n_comp


def test_discard_partial_removes_failed_run_rows_but_review_history_stays_append_only(session):
    from sqlalchemy.exc import IntegrityError

    from app.engine.run import _discard_partial
    from app.models import InvestigationRun

    co = Company(cik="0000000044", name="Retry Co")
    session.add(co)
    session.flush()
    inv = Investigation(company_id=co.id, title="t", topic_key="debt", fiscal_year_from=2023, fiscal_year_to=2024, filing_ids=[], config={})
    session.add(inv)
    session.flush()
    run = InvestigationRun(investigation_id=inv.id, run_number=1, status="failed")
    session.add(run)
    session.flush()

    def finding(fp):
        f = Finding(run_id=run.id, investigation_id=inv.id, company_id=co.id, seq=1, category=C.OMISSION, topic="debt", subject="s",
                    title="t", explanation="e", signal="low", signal_score=0.1, coverage_ratio=1.0, fingerprint=fp)
        session.add(f)
        session.flush()
        return f

    f = finding("a")
    session.add(ReviewEvent(finding_id=f.id, action="carry_over", new_status="confirmed"))
    session.commit()
    _discard_partial(session, run)
    session.commit()
    assert session.query(Finding).filter_by(run_id=run.id).count() == 0 and session.query(ReviewEvent).count() == 0
    g = finding("b")
    session.add(ReviewEvent(finding_id=g.id, action="status", new_status="confirmed"))
    session.commit()
    with pytest.raises(IntegrityError):
        session.query(ReviewEvent).filter_by(finding_id=g.id).delete()
        session.commit()
    session.rollback()


def test_claims_of_an_older_extractor_are_never_mixed_into_a_run(session, monkeypatch):
    """After an extractor upgrade a filing must be re-processed: old claims stay (earlier findings cite them) but runs,
    search and indexing read only the current version, and readiness reports the filing as not processed."""
    from app.jobs.upgrade import requeue_stale, stale_filing_ids
    from app.engine.run import RunContext
    from app.models import IngestionJob

    monkeypatch.setattr(hybrid, "embed", lambda texts: np.vstack([vec(0, 1)] * len(texts)))
    co = Company(cik="0000000045", name="Upgrade Co")
    session.add(co)
    session.flush()
    a = _filing(session, co, "0000000045-23-000001", 2023, date(2023, 11, 3), E23, [("Net sales increased due to higher volume.", vec(0, 1))])
    b = _filing(session, co, "0000000045-24-000001", 2024, date(2024, 11, 1), E24, [("Net sales decreased due to lower volume.", vec(0, 1))])
    a.status = b.status = "processed"
    session.commit()
    assert stale_filing_ids(session) & {a.id, b.id} == set()
    session.query(Claim).filter(Claim.filing_id == a.id).update({Claim.pipeline_version: "c0"})
    session.commit()
    assert stale_filing_ids(session, [a.id, b.id]) == {a.id}
    inv = Investigation(company_id=co.id, title="Upgrade", topic_key="debt", fiscal_year_from=2023, fiscal_year_to=2024,
                        filing_ids=[a.id, b.id], config={"use_nli": False})
    session.add(inv)
    session.commit()
    run = start_run(session, inv)
    rc = RunContext(session, run)
    assert rc.claims_of(a) == [] and len(rc.claims_of(b)) == 1
    hits_a, _ = hybrid.search_filing(session, a, query="net sales", match='"net" OR "sales"', k=5)
    hits_b, _ = hybrid.search_filing(session, b, query="net sales", match='"net" OR "sales"', k=5)
    assert hits_a == [] and len(hits_b) == 1
    assert requeue_stale(session) == 1
    assert session.get(Filing, a.id).status == "queued"
    job = session.query(IngestionJob).filter_by(kind="process_filing", filing_id=a.id).one()
    assert job.status == "queued" and job.payload["filing_id"] == a.id
    assert requeue_stale(session) == 0  # not processed yet, so no longer "processed": nothing new is queued
