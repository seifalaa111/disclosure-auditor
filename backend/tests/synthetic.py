"""Synthetic filings for engine and API tests: real claim extraction (build_claim) over hand-written sentences,
hand-built 8-dimensional vectors instead of the embedding model (FAKE vectors, labelled), XBRL facts inserted directly."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from app.claims.extractor import EXTRACTOR_VERSION, build_claim, text_hash
from app.models import Claim, ClaimEmbedding, Company, EvidencePassage, Filing, FilingDocument, FilingSection, FinancialFact, Investigation
from app.retrieval import hybrid
from app.retrieval.embeddings import model_name, to_blob

E23, E24 = date(2023, 9, 30), date(2024, 9, 28)


DIM = 8


def vec(*xs):
    v = np.zeros(DIM, dtype=np.float32)
    v[: len(xs)] = xs
    return v / np.linalg.norm(v)


def _filing(session, co, acc, fy, filed, end, sentences, facts=()):
    f = Filing(company_id=co.id, accession_number=acc, form="10-K", filing_date=filed, report_date=end, fiscal_year=fy,
               index_url="https://www.sec.gov/x", primary_document_url=f"https://www.sec.gov/{acc}.htm", status="processed")
    session.add(f)
    session.flush()
    text = "\n\n".join(t for t, _ in sentences)
    doc = FilingDocument(filing_id=f.id, url=f.primary_document_url, canonical_text=text, processed_version="p1")
    session.add(doc)
    session.flush()
    sec = FilingSection(document_id=doc.id, pipeline_version="p1", item_code="7", title="Item 7", start_offset=0, end_offset=len(text),
                        detection_method="item_heading", confidence=0.95, ordinal=0)
    session.add(sec)
    session.flush()
    pos = 0
    for t, v in sentences:
        p = EvidencePassage(document_id=doc.id, section_id=sec.id, pipeline_version=EXTRACTOR_VERSION, start_offset=pos, end_offset=pos + len(t), text=t)
        session.add(p)
        session.flush()
        d = build_claim(t, pos, pos + len(t), SimpleNamespace(id=sec.id, item_code="7", confidence=0.95), (pos, pos + len(t)),
                        filing_fy=fy, period_end=end, fact_spans=[])
        c = Claim(company_id=co.id, filing_id=f.id, document_id=doc.id, section_id=sec.id, passage_id=p.id, pipeline_version=EXTRACTOR_VERSION,
                  fiscal_year=fy, filing_date=filed, section_code="7", claim_type=d.claim_type, secondary_types=d.secondary_types,
                  subject=d.subject, predicate=d.predicate, text=t, text_hash=text_hash(t), start_offset=pos, end_offset=pos + len(t),
                  numbers=d.numbers, unit=d.unit, currency=d.currency, period=d.period, scope=d.scope, conditions=d.conditions,
                  modality=d.modality, confidence=d.confidence)
        session.add(c)
        session.flush()
        session.add(ClaimEmbedding(claim_id=c.id, model=model_name(), dim=DIM, vector=to_blob(v)))
        pos += len(t) + 2
    for concept, value, start in facts:
        session.add(FinancialFact(company_id=co.id, filing_id=f.id, document_id=doc.id, source="inline", concept=concept, unit="USD",
                                  value=str(value), value_float=value, decimals=-6, tolerance=0.5e6, period_start=start, period_end=end,
                                  dims_key="", form="10-K", filed=filed))
    session.flush()
    return f


def build_scenario(session, monkeypatch):
    monkeypatch.setattr(hybrid, "embed", lambda texts: np.vstack([vec(1, 0.3, 0.3)] * len(texts)))
    co = Company(cik="0000000042", name="Synthetic Co")
    session.add(co)
    session.flush()
    a = _filing(session, co, "0000000042-23-000001", 2023, date(2023, 11, 3), E23, [
        ("As of September 30, 2023, the Company had total term debt of $100 million.", vec(1, 0.1)),
        ("In June 2023, the Company experienced a material cybersecurity incident affecting its debt servicing systems.", vec(1, 0, 0.5)),
        ("The Company maintains a revolving credit facility of $50 million that expires in 2026.", vec(1, 0, 0, 0.6)),
    ], facts=[("us-gaap:LongTermDebt", 100e6, None)])
    b = _filing(session, co, "0000000042-24-000001", 2024, date(2024, 11, 1), E24, [
        ("As of September 28, 2024, the Company had total term debt of $70 million.", vec(1, 0.12)),
        ("The Company has never experienced a material cybersecurity incident affecting its debt servicing systems.", vec(1, 0, 0.52)),
        ("During 2024, the Company repaid $30 million of term debt.", vec(0.6, 0, 0, 0, 0.8)),
    ], facts=[("us-gaap:LongTermDebt", 70e6, None), ("us-gaap:RepaymentsOfLongTermDebt", -30e6, date(2023, 10, 1))])
    inv = Investigation(company_id=co.id, title="Synthetic debt", topic_key="debt", fiscal_year_from=2023, fiscal_year_to=2024,
                        filing_ids=[a.id, b.id], config={"use_nli": False, "detect_new_disclosures": False})
    session.add(inv)
    session.commit()
    return inv
