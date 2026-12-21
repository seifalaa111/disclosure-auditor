"""Hybrid retrieval and cross-year alignment with hand-built vectors (no model load)."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np

from app.alignment.align import ALIGN_THRESHOLD, align, pair_score
from app.claims.extractor import EXTRACTOR_VERSION, text_hash
from app.models import Claim, ClaimEmbedding, Company, EvidencePassage, Filing, FilingDocument, FilingSection
from app.retrieval.embeddings import model_name, to_blob
from app.retrieval.hybrid import search_filing
from app.retrieval.topics import TOPICS, custom_topic, fts_query, get_topic

DIM = 8


def unit(*xs):
    v = np.zeros(DIM, dtype=np.float32)
    for i, x in enumerate(xs):
        v[i] = x
    return v / np.linalg.norm(v)


def fake(cid, text, subject="term debt", ctype="debt_liability", section="7", numbers=(), instruments=()):
    return SimpleNamespace(id=cid, text=text, text_hash=text_hash(text), subject=subject, claim_type=ctype, secondary_types=[],
                           section_code=section, numbers=[{"unit_kind": u} for u in numbers], scope={"instruments": list(instruments)})


def test_fts_query_is_sanitized():
    q = fts_query(TOPICS["debt"])
    assert '"commercial paper"' in q and '"borrowing"*' in q
    evil = custom_topic('debt" OR 1=1; DROP TABLE claims; --')
    q2 = fts_query(evil)
    assert ";" not in q2 and "=" not in q2 and q2.count('"') % 2 == 0


def test_get_topic():
    assert get_topic("debt").concepts
    assert get_topic("custom", "supplier concentration in Asia").custom
    for bad in (("nope", None), ("custom", "  ")):
        try:
            get_topic(*bad)
        except (KeyError, ValueError):
            continue
        raise AssertionError(bad)


def test_alignment_pairs_identical_and_reworded_one_to_one():
    a1 = fake(1, "The Company had $106.6 billion of notes.", numbers=("currency",), instruments=("term debt",))
    a2 = fake(2, "The Company issues commercial paper.", subject="commercial paper outstanding")
    b1 = fake(11, "The Company had $97.3 billion of notes.", numbers=("currency",), instruments=("term debt",))
    b2 = fake(12, "The Company issues commercial paper.", subject="commercial paper outstanding")
    b3 = fake(13, "Weather can disrupt stores.", subject="retail stores", ctype="risk_disclosure", section="1A")
    vecs = {1: unit(1, 0.05), 11: unit(1, 0.1), 2: unit(0, 1), 12: unit(0, 1), 13: unit(0, 0, 1)}
    als, ua, ub = align([a1, a2], [b1, b2, b3], vecs)
    pairs = {(x.earlier_id, x.later_id): x for x in als}
    assert set(pairs) == {(1, 11), (2, 12)}
    assert pairs[(2, 12)].identical and pairs[(2, 12)].score == 1.0
    assert not pairs[(1, 11)].ambiguous and pairs[(1, 11)].score > 0.9
    assert ua == [] and [b.id for b in ub] == [13]


def test_alignment_marks_ambiguity_and_respects_threshold():
    a = fake(1, "Commercial paper was $6.0 billion.", subject="commercial paper outstanding", numbers=("currency",))
    b1 = fake(11, "Commercial paper was $10.0 billion.", subject="commercial paper outstanding", numbers=("currency",))
    b2 = fake(12, "Commercial paper totaled $10.0 billion.", subject="commercial paper outstanding", numbers=("currency",))
    vecs = {1: unit(1, 0.1), 11: unit(1, 0.12), 12: unit(1, 0.13)}
    als, _, _ = align([a], [b1, b2], vecs)
    assert len(als) == 1 and als[0].ambiguous and als[0].alternatives
    far = fake(13, "Unrelated text.", subject="net sales", ctype="revenue_performance", section="1A")
    als2, ua, _ = align([a], [far], {1: unit(1), 13: unit(0, 1)})
    assert als2 == [] and ua == [a]
    s, _ = pair_score(a, far, unit(1), unit(0, 1))
    assert s < ALIGN_THRESHOLD


def _seed(session):
    co = Company(cik="0000000001", name="Test Co")
    session.add(co)
    session.flush()
    f = Filing(company_id=co.id, accession_number="0000000001-24-000001", form="10-K", filing_date=date(2024, 11, 1),
               index_url="https://www.sec.gov/x", fiscal_year=2024)
    session.add(f)
    session.flush()
    d = FilingDocument(filing_id=f.id, url="https://www.sec.gov/x.htm", canonical_text="x" * 1000)
    session.add(d)
    session.flush()
    sec = FilingSection(document_id=d.id, pipeline_version="p1", item_code="7", title="Item 7", start_offset=0, end_offset=1000,
                        detection_method="item_heading", confidence=0.95, ordinal=0)
    session.add(sec)
    session.flush()
    p = EvidencePassage(document_id=d.id, section_id=sec.id, pipeline_version=EXTRACTOR_VERSION, start_offset=0, end_offset=1000, text="x")
    session.add(p)
    session.flush()
    rows = [
        ("term debt principal", "debt_liability", "The Company had term debt principal of $97.3 billion.", unit(1, 0.2)),
        ("commercial paper outstanding", "debt_liability", "Commercial paper outstanding was $10.0 billion.", unit(0.8, 0.6)),
        ("net sales", "revenue_performance", "Net sales increased due to iPhone.", unit(0, 0, 1)),
        ("retail stores", "risk_disclosure", "Stores can be disrupted by weather.", unit(0, 0, 0, 1)),
    ]
    ids = []
    for i, (subj, ctype, text, v) in enumerate(rows):
        c = Claim(company_id=co.id, filing_id=f.id, document_id=d.id, section_id=sec.id, passage_id=p.id, pipeline_version=EXTRACTOR_VERSION,
                  fiscal_year=2024, filing_date=f.filing_date, section_code="7", claim_type=ctype, subject=subj, text=text,
                  text_hash=text_hash(text), start_offset=i * 10, end_offset=i * 10 + 5, modality="fact", confidence=0.8)
        session.add(c)
        session.flush()
        session.add(ClaimEmbedding(claim_id=c.id, model=model_name(), dim=DIM, vector=to_blob(v)))
        ids.append(c.id)
    session.commit()
    return f, ids


def test_hybrid_search_fuses_and_applies_floor(session):
    f, ids = _seed(session)
    topic = TOPICS["debt"]
    hits, trace = search_filing(session, f, query="debt", match=fts_query(topic), topic=topic, sections=topic.sections, query_vec=unit(1, 0.1))
    got = [h.claim_id for h in hits]
    assert got[:2] == ids[:2]  # debt claims first, by fused score
    assert ids[2] not in got and ids[3] not in got  # below the dense floor and no keyword support
    assert trace["bm25_hits"] >= 2 and hits[0].bm25_rank is not None and hits[0].boosts.get("subject")
    assert any(r.startswith("semantic similarity") for r in hits[0].reasons)


def test_hybrid_search_without_vectors_uses_keywords_only(session):
    f, ids = _seed(session)
    session.query(ClaimEmbedding).delete()
    session.commit()
    topic = TOPICS["debt"]
    hits, trace = search_filing(session, f, query="debt", match=fts_query(topic), topic=topic, sections=topic.sections, query_vec=unit(1))
    assert trace["dense"] == "no vectors for this filing"
    assert [h.claim_id for h in hits] and all(h.dense is None and h.bm25_rank for h in hits)
