"""LIVE (real filings + local MiniLM): topic retrieval per year and cross-year alignment."""
from __future__ import annotations

import pytest

from app.alignment.align import align
from app.jobs import handlers  # noqa: F401
from app.jobs import queue
from app.jobs.worker import run_one
from app.models import Claim, ClaimEmbedding, Filing, IngestionJob
from app.retrieval.hybrid import claim_vectors, search_topic
from app.retrieval.topics import TOPICS
from app.sec import client as client_mod
from app.sec.client import SecClient
from app.sec.ingest import refresh_company

pytestmark = pytest.mark.live


def test_debt_topic_aligns_across_years(session, live_settings):
    c = SecClient(live_settings)
    client_mod.set_client(c)
    try:
        refresh_company(session, c, "320193", fy_from=2023)
        session.commit()
        filings = {}
        for acc in ("0000320193-23-000106", "0000320193-24-000123"):
            f = session.query(Filing).filter_by(accession_number=acc).one()
            queue.enqueue(session, "fetch_filing", f"fetch:{acc}", {"filing_id": f.id, "process": True}, filing_id=f.id)
            session.commit()
            filings[acc] = f
        while run_one():
            pass
    finally:
        client_mod.set_client(None)
        c.close()
    session.expire_all()
    assert {j.status for j in session.query(IngestionJob)} == {"succeeded"}
    f23, f24 = (session.query(Filing).filter_by(accession_number=a).one() for a in ("0000320193-23-000106", "0000320193-24-000123"))
    for f in (f23, f24):
        n_claims = session.query(Claim).filter_by(filing_id=f.id).count()
        n_vec = session.query(ClaimEmbedding).join(Claim, Claim.id == ClaimEmbedding.claim_id).filter(Claim.filing_id == f.id).count()
        assert n_claims == n_vec > 300

    topic = TOPICS["debt"]
    h23, t23 = search_topic(session, f23, topic)
    h24, _ = search_topic(session, f24, topic)
    assert t23["dense"] == "ok" and len(h23) >= 15 and len(h24) >= 15
    top = session.get(Claim, h24[0].claim_id)
    assert top.subject == "term debt principal"
    c23 = [session.get(Claim, h.claim_id) for h in h23]
    c24 = [session.get(Claim, h.claim_id) for h in h24]
    assert all(c.claim_type in topic.claim_types or set(c.secondary_types) & set(topic.claim_types) or c.subject in topic.subjects
               for c in c24[:15])
    als, ua, ub = align(c23, c24, claim_vectors(session, [x.id for x in c23 + c24]))
    by_pair = {(session.get(Claim, a.earlier_id).subject, session.get(Claim, a.later_id).subject, session.get(Claim, a.earlier_id).section_code): a for a in als}
    principal = by_pair[("term debt principal", "term debt principal", "7")]
    assert principal.score > 0.9 and not principal.ambiguous and not principal.identical
    a, b = session.get(Claim, principal.earlier_id), session.get(Claim, principal.later_id)
    assert a.numbers[0]["value"] == 106.6e9 and b.numbers[0]["value"] == 97.3e9
    assert sum(1 for x in als if x.identical) >= 5
    assert sum(1 for x in als if x.ambiguous) <= 2
    assert len(als) >= 0.8 * min(len(c23), len(c24))
