"""Job handlers. Each handler receives (session, job) and returns a result dict."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import Company, Filing, IngestionJob
from ..sec.client import SecNotFound, get_client
from ..sec.ingest import fetch_filing_document, ingest_companyfacts, refresh_company
from . import queue
from .worker import PermanentJobError, handler


@handler("fetch_filing")
def fetch_filing(session: Session, job: IngestionJob) -> dict:
    filing = session.get(Filing, job.payload["filing_id"])
    if filing is None:
        raise PermanentJobError("Filing no longer exists")
    filing.status = "fetching"
    session.commit()
    try:
        doc = fetch_filing_document(session, get_client(), filing)
    except SecNotFound as exc:
        filing.status, filing.last_error = "failed", str(exc)
        session.commit()
        raise PermanentJobError(str(exc)) from exc
    except Exception as exc:
        filing.status, filing.last_error = "failed", f"{type(exc).__name__}: {exc}"
        session.commit()
        raise
    session.commit()
    result = {"document_id": doc.id, "bytes": doc.byte_size, "sha256": doc.sha256}
    if job.payload.get("process"):
        pj, created = queue.enqueue(
            session,
            "process_filing",
            f"process:{filing.accession_number}",
            {"filing_id": filing.id, "document_id": doc.id},
            filing_id=filing.id,
        )
        session.commit()
        result["process_job_id"] = pj.id
    return result


@handler("refresh_company")
def refresh_company_job(session: Session, job: IngestionJob) -> dict:
    try:
        company, counts = refresh_company(session, get_client(), job.payload["cik"], fy_from=job.payload.get("fy_from"))
    except SecNotFound as exc:
        raise PermanentJobError(f"SEC has no submissions for CIK {job.payload['cik']}") from exc
    session.commit()
    return {"company_id": company.id, "cik": company.cik, "name": company.name, **counts}


@handler("company_facts")
def company_facts(session: Session, job: IngestionJob) -> dict:
    company = session.get(Company, job.payload["company_id"])
    if company is None:
        raise PermanentJobError("Company no longer exists")
    result = ingest_companyfacts(session, get_client(), company)
    session.commit()
    return result


@handler("process_filing")
def process_filing(session: Session, job: IngestionJob) -> dict:
    from ..models import FilingDocument
    from ..processing.pipeline import process_document

    filing = session.get(Filing, job.payload["filing_id"])
    doc = session.get(FilingDocument, job.payload["document_id"])
    if filing is None or doc is None:
        raise PermanentJobError("Filing or document no longer exists")
    filing.status = "processing"
    session.commit()
    try:
        report = process_document(session, filing, doc, force=bool(job.payload.get("force")))
        stage_hook = POST_PROCESS_HOOKS
        for hook in stage_hook:
            report.update(hook(session, filing, doc, force=bool(job.payload.get("force"))))
        # process_document returns early for a document already parsed with this pipeline version (a re-process for a
        # newer claim extractor): the filing still ends "processed", or it would stay "processing" for good.
        filing.status, filing.status_detail, filing.last_error = "processed", None, None
        if filing.processed_at is None:
            filing.processed_at = datetime.now(timezone.utc)
        session.commit()
    except Exception as exc:
        session.rollback()
        filing = session.get(Filing, job.payload["filing_id"])
        filing.status, filing.last_error = "failed", f"{type(exc).__name__}: {exc}"
        session.commit()
        raise
    return report


# Later pipeline stages (claim extraction, indexing) register here.
POST_PROCESS_HOOKS: list = []


def _claims_stage(session: Session, filing: Filing, doc, force: bool = False) -> dict:
    from ..claims.extractor import extract_claims

    return {"claims": extract_claims(session, filing, doc, force=force)}


POST_PROCESS_HOOKS.append(_claims_stage)


def _index_stage(session: Session, filing: Filing, doc, force: bool = False) -> dict:
    from ..retrieval.index import index_filing_claims

    return {"index": index_filing_claims(session, filing, force=force)}


POST_PROCESS_HOOKS.append(_index_stage)


@handler("run_investigation")
def run_investigation(session: Session, job: IngestionJob) -> dict:
    from datetime import datetime, timezone

    from ..engine.run import execute_run
    from ..models import InvestigationRun

    run = session.get(InvestigationRun, job.payload["run_id"])
    if run is None:
        raise PermanentJobError("Run no longer exists")
    if run.status == "succeeded":  # duplicate delivery: nothing to do, and no second round of paid LLM calls
        return {"run_id": run.id, "findings": (run.counts or {}).get("findings"), "by_category": (run.counts or {}).get("by_category"),
                "already_succeeded": True}
    try:
        counts = execute_run(session, run)
    except ValueError as exc:  # configuration problems (too few filings, unprocessed filings) do not improve on retry
        session.rollback()
        run = session.get(InvestigationRun, job.payload["run_id"])
        run.status, run.error, run.finished_at = "failed", str(exc), datetime.now(timezone.utc)
        session.commit()
        raise PermanentJobError(str(exc)) from exc
    except Exception as exc:
        session.rollback()
        run = session.get(InvestigationRun, job.payload["run_id"])
        run.status, run.error = "failed", f"{type(exc).__name__}: {exc}"
        session.commit()
        raise
    llm = _llm_stage(session, run)
    return {"run_id": run.id, "findings": counts.get("findings"), "by_category": counts.get("by_category"), "llm": llm}


def _llm_stage(session: Session, run) -> dict:
    """Optional explanations. A provider failure never fails the run: findings and rules explanations already stand."""
    import logging

    from ..config import get_settings
    from ..llm.explain import explain_run

    from ..settings_store import effective_settings

    settings = effective_settings(session, get_settings())
    if settings.llm_provider == "none":
        return {"provider": "none"}
    if not settings.llm_auto_explain:
        return {"provider": settings.llm_provider, "auto_explain": False}  # explanations are made on request
    try:
        return explain_run(session, run, settings=settings)
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        logging.getLogger(__name__).warning("llm stage failed: %s", exc)
        return {"provider": settings.llm_provider, "error": f"{type(exc).__name__}"}
