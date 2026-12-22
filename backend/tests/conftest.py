from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

from app import db as dbmod  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Base, make_engine  # noqa: E402
from app.schema_extras import create_extras  # noqa: E402
from app import models  # noqa: E402,F401


def pytest_configure(config):
    config.addinivalue_line("markers", "live: hits the real SEC EDGAR API (network required)")
    config.addinivalue_line("markers", "models: loads local ML models (slow)")
    config.addinivalue_line("markers", "ai_live: calls a real AI provider API (uses free-tier quota; needs keys in .env)")


AI_ENV = ["AI_PROVIDER", "LLM_PROVIDER", "AI_MODEL", "AI_MODEL_STRONG", "AI_MODEL_CHEAP", "LLM_MODEL_STRONG", "LLM_MODEL_CHEAP", "AI_API_KEY",
          "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "AI_AUTO_EXPLAIN",
          "API_TOKEN", "API_TOKENS", "SESSION_SECRET", "TRUSTED_PROXIES"]


@pytest.fixture(autouse=True)
def _isolate_ai_and_network(request, monkeypatch):
    """No test may reach a real AI provider by accident: the project .env holds real keys. Environment variables win
    over .env, so blanking them here makes every Settings() see no provider and no keys. Tests marked ai_live build
    their Settings from the .env file explicitly. Tests that are not live/ai_live/models also cannot open
    non-loopback network connections."""
    from app.config import get_settings
    from app.llm import registry

    for k in AI_ENV:
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("AI_PROVIDER", "none")
    monkeypatch.setenv("AI_AUTO_EXPLAIN", "false")
    get_settings.cache_clear()
    registry.STATUS.clear()
    marks = {m.name for m in request.node.iter_markers()}
    if not marks & {"live", "ai_live", "models"}:
        import socket

        real_connect = socket.socket.connect

        def guarded(self, address):
            host = address[0] if isinstance(address, tuple) else address
            if host not in ("127.0.0.1", "::1", "localhost"):
                raise RuntimeError(f"unit test tried to open a network connection to {host!r}")
            return real_connect(self, address)

        monkeypatch.setattr(socket.socket, "connect", guarded)
    yield
    get_settings.cache_clear()


@pytest.fixture
def tmp_settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path / "data", llm_provider="none", run_worker=False)


@pytest.fixture
def engine(tmp_path):
    # TEST_DATABASE_URL runs the same tests on another database (PostgreSQL); each test then gets an empty schema.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    eng = make_engine(url)
    if eng.dialect.name == "postgresql":
        from sqlalchemy import text

        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    Base.metadata.create_all(eng)
    with eng.begin() as conn:
        create_extras(conn)
    dbmod.set_engine(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    s = dbmod.session_factory()()
    yield s
    s.close()


@pytest.fixture(scope="session")
def live_settings(tmp_path_factory) -> Settings:
    d = Path(os.environ.get("AUDITOR_TEST_CACHE", tmp_path_factory.mktemp("livecache")))
    return Settings(data_dir=d, llm_provider="none", run_worker=False)
