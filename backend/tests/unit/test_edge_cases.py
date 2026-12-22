"""Spec section 15 critical edge cases that no other test file names directly. The full map of the eighteen cases to
their tests is in docs/TESTING.md."""
from __future__ import annotations

import copy
from datetime import date
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import db as dbmod
from app.claims.extractor import build_claim
from app.engine import classifier as C
from app.engine.context import ContextInput, check_accounting_changes, check_risk_exposure_change
from app.engine.evidence import claim_evidence, verify_slice
from app.engine.numeric import compare_values, pair_numbers
from app.engine.periods import FiscalCalendar
from app.engine.run import Draft, _required_verified
from app.engine.semantic import compare_text
from app.jobs import queue, worker
from app.models import AppSetting, IngestionJob

CAL = FiscalCalendar({2023: date(2023, 9, 30), 2024: date(2024, 9, 28)})
E23, E24 = date(2023, 9, 30), date(2024, 9, 28)
SEC = SimpleNamespace(id=1, item_code="7", confidence=0.95)
SEC1A = SimpleNamespace(id=2, item_code="1A", confidence=0.95)


def claim(text, fy, end, sec=SEC):
    d = build_claim(text, 0, len(text), sec, (0, len(text)), filing_fy=fy, period_end=end, fact_spans=[])
    assert d is not None, text
    return SimpleNamespace(text=text, modality=d.modality, period=d.period, numbers=d.numbers, scope=d.scope, subject=d.subject)


A = "As of September 30, 2023, the Company had $5.0 billion of term debt outstanding."
B = "As of September 28, 2024, the Company had $4.0 billion of term debt outstanding."


def test_different_currencies_are_never_compared():
    a, b = claim(A, 2023, E23), claim(B, 2024, E24)
    assert pair_numbers(a.numbers, b.numbers, CAL, E23, E24).pairs, "same currency: the two levels pair"
    eur = copy.deepcopy(b.numbers)
    for n in eur:
        n["currency"] = "EUR"
    assert not pair_numbers(a.numbers, eur, CAL, E23, E24).pairs  # dollars and euros never meet in a comparison


def test_different_units_never_compare_and_scales_normalise():
    a = claim(A, 2023, E23)
    pct = copy.deepcopy(claim(B, 2024, E24).numbers)
    for n in pct:
        n["unit_kind"], n["currency"] = "percent", None
    assert not pair_numbers(a.numbers, pct, CAL, E23, E24).pairs  # a percentage is not an amount
    # "$5.0 billion" and "$5,000 million" are the same figure written at two scales.
    m = claim("As of September 28, 2024, the Company had $5,000 million of term debt outstanding.", 2024, E24)
    pr = pair_numbers(a.numbers, m.numbers, CAL, E23, E24)
    assert pr.pairs
    p = pr.pairs[0]
    cmp = compare_values(p.earlier["value"], p.earlier["tolerance"], p.later["value"], p.later["tolerance"])
    assert cmp["within_tolerance"] and abs(p.earlier["value"] - p.later["value"]) < 1


def test_changed_accounting_method_is_reported_as_context():
    later = [SimpleNamespace(id=1, filing_id=2, section_code="8", start_offset=0, end_offset=90,
                             text="In fiscal 2024 the Company adopted ASU 2023-07, which changed how segment lease costs are presented."),
             SimpleNamespace(id=2, filing_id=2, section_code="8", start_offset=100, end_offset=160,
                             text="Lease liabilities were $10.4 billion as of the end of the year.")]
    ci = ContextInput(earlier=SimpleNamespace(), later=SimpleNamespace(), later_claims=later, subject_terms=["lease"])
    r = check_accounting_changes(ci)
    assert r["performed"] and r["found"] and r["evidence"][0]["claim_id"] == 1
    ci_unrelated = ContextInput(earlier=SimpleNamespace(), later=SimpleNamespace(), later_claims=later, subject_terms=["commercial paper"])
    r2 = check_accounting_changes(ci_unrelated)
    assert not r2["found"] and "elsewhere" in r2["note"]  # the change is mentioned, but not linked to this subject


def test_legitimate_risk_reduction_is_a_change_for_review_not_a_contradiction():
    a = claim("Changes in interest rates could materially and adversely affect the Company's financial condition.", 2023, E23, SEC1A)
    b = claim("Changes in interest rates may affect the Company's financial condition.", 2024, E24, SEC1A)
    sem = compare_text(a.text, b.text, a.modality, b.modality, use_nli=False, run_nli=False)
    dec = C.classify_text_pair(identical=False, ambiguous=False, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                               b_scope=b.scope, relation="same", pairing=pair_numbers([], [], CAL, E23, E24), semantic=sem,
                               threshold=0.05, use_nli=False, a_has_numbers=False, b_has_numbers=False)
    assert dec.category != C.POTENTIAL_CONTRADICTION
    ci = ContextInput(earlier=SimpleNamespace(), later=SimpleNamespace(), later_claims=[], subject_terms=["interest rate"],
                      earlier_text=a.text, later_text=b.text)
    r = check_risk_exposure_change(ci)
    assert r["found"] and "Intensity words 2 -> 0" in r["note"]  # the softer wording is surfaced for the analyst


def test_evidence_that_does_not_re_slice_from_the_filing_is_dropped():
    text = "Item 7. As of September 28, 2024, the Company had $4.0 billion of term debt outstanding. More text."
    s = text.index("As of")
    e = text.index("outstanding.") + len("outstanding.")
    doc = SimpleNamespace(id=1, canonical_text=text)
    filing = SimpleNamespace(id=2, primary_document_url="https://www.sec.gov/x.htm")
    c = SimpleNamespace(section_id=3, start_offset=s, end_offset=e, text=text[s:e], numbers=[])
    good = claim_evidence("later", c, doc, filing)
    assert good.verified and verify_slice(doc, s, e, text[s:e])
    drifted = SimpleNamespace(id=1, canonical_text=text.replace("$4.0", "$4.5"))  # the stored document no longer holds the quote
    bad = claim_evidence("later", c, drifted, filing)
    assert not bad.verified
    d = Draft.__new__(Draft)
    d.evidence = [good]
    assert _required_verified(d)
    d.evidence = [good, bad]
    assert not _required_verified(d)  # a candidate whose quote cannot be re-sliced is never shown


def test_database_interruption_mid_job_rolls_back_and_retries(session):
    calls = []

    @worker.handler("db_blip_test")
    def _blip(s, job):
        calls.append(job.attempts)
        s.add(AppSetting(key="half_written", value={"x": 1}))
        s.flush()
        if len(calls) == 1:
            raise OperationalError("UPDATE ...", {}, Exception("database is locked"))
        return {"ok": True}

    job, _ = queue.enqueue(session, "db_blip_test", "blip-1", {}, max_attempts=3)
    session.commit()
    sm = dbmod.session_factory()
    assert worker.run_one(sm)
    with sm() as s:
        j = s.get(IngestionJob, job.id)
        assert j.status == "queued" and "OperationalError" in j.error and j.next_attempt_at is not None
        assert s.scalar(select(AppSetting).where(AppSetting.key == "half_written")) is None  # nothing half-written survives
        j.next_attempt_at = None
        s.commit()
    assert worker.run_one(sm)
    with sm() as s:
        assert s.get(IngestionJob, job.id).status == "succeeded"
        assert s.scalar(select(AppSetting).where(AppSetting.key == "half_written")) is not None
    worker.HANDLERS.pop("db_blip_test", None)
