"""Application settings, read from environment variables and an optional .env file.

No secret has a default value. The SEC User-Agent default is a generic product
identifier; operators should set their own contact in SEC_USER_AGENT.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

DEFAULT_USER_AGENT = "FinancialDisclosureAuditor/1.0 (research tool; contact: admin@example.com)"


PROVIDER_NAMES = ("none", "gemini", "groq", "openrouter", "mistral", "ollama", "anthropic")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    data_dir: Path = Field(default=PROJECT_DIR / "data")
    database_url: str | None = None

    sec_user_agent: str = DEFAULT_USER_AGENT
    sec_max_rps: float = 5.0
    sec_timeout_s: float = 30.0
    sec_max_retries: int = 4

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    nli_model: str = "cross-encoder/nli-deberta-v3-xsmall"
    nli_enabled: bool = True

    # AI layer (advisory explanations only; see docs/AI_PROVIDER_EVALUATION.md). Code default is "none" so nothing is sent
    # anywhere until a provider is chosen; .env.example selects gemini. AI_* names are preferred, LLM_* still work.
    llm_provider: str = Field("none", validation_alias=AliasChoices("AI_PROVIDER", "LLM_PROVIDER"))
    # Optional overrides; empty means the provider's default chain (app/llm/registry.py). A comma-separated list is a
    # fallback chain tried in order when a model is overloaded, unavailable or retired.
    llm_model_strong: str | None = Field(None, validation_alias=AliasChoices("AI_MODEL_STRONG", "LLM_MODEL_STRONG"))
    llm_model_cheap: str | None = Field(None, validation_alias=AliasChoices("AI_MODEL_CHEAP", "LLM_MODEL_CHEAP"))
    ai_model: str | None = Field(None, validation_alias=AliasChoices("AI_MODEL"))  # sets both tiers when given
    # Credentials: environment only, never stored in the database or returned by the API.
    ai_api_key: str | None = Field(None, validation_alias=AliasChoices("AI_API_KEY"))  # used for the active provider when its own key is unset
    gemini_api_key: str | None = Field(None, validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"))
    groq_api_key: str | None = Field(None, validation_alias=AliasChoices("GROQ_API_KEY"))
    openrouter_api_key: str | None = Field(None, validation_alias=AliasChoices("OPENROUTER_API_KEY"))
    mistral_api_key: str | None = Field(None, validation_alias=AliasChoices("MISTRAL_API_KEY"))
    anthropic_api_key: str | None = Field(None, validation_alias=AliasChoices("ANTHROPIC_API_KEY"))
    ollama_base_url: str = Field("http://127.0.0.1:11434", validation_alias=AliasChoices("OLLAMA_BASE_URL"))
    llm_reasoning: str = Field("low", validation_alias=AliasChoices("AI_REASONING", "LLM_REASONING"))  # low | medium | high | provider_default
    llm_billing: str = Field("free", validation_alias=AliasChoices("AI_BILLING", "LLM_BILLING"))  # free (cost recorded as 0) | paid (estimated)
    llm_auto_explain: bool = Field(False, validation_alias=AliasChoices("AI_AUTO_EXPLAIN", "LLM_AUTO_EXPLAIN"))  # explain after each run, else on demand
    llm_max_input_tokens: int = 6000
    llm_max_output_tokens: int = 2000
    llm_timeout_s: float = 25.0  # per request; one slow request must not use the whole llm_deadline_s
    llm_max_retries: int = 2
    llm_max_retry_wait_s: float = 20.0
    llm_max_calls_per_run: int = 25
    # Wall-clock limit for one explanation across retries and fallback models, so an analyst never waits minutes.
    llm_deadline_s: float = Field(45.0, validation_alias=AliasChoices("AI_DEADLINE_S", "LLM_DEADLINE_S"))
    # Second provider tried when the primary fails for reasons another provider can avoid (overload, timeout,
    # retired model, rate limit, quota). Never used after an auth or billing failure of the primary's own making.
    llm_fallback_provider: str = Field("none", validation_alias=AliasChoices("AI_FALLBACK_PROVIDER", "LLM_FALLBACK_PROVIDER"))

    api_host: str = "127.0.0.1"
    api_port: int = 8020
    api_token: str | None = None
    # Optional per-analyst tokens "name:token,name2:token2"; the name becomes the review actor and the rate-limit identity.
    api_tokens: str | None = None
    # Signs the browser session cookie used to tell analysts apart for rate limiting; generated per process when unset.
    session_secret: str | None = None
    # Peers allowed to set X-Forwarded-For (comma-separated IPs). Empty: the header is ignored.
    trusted_proxies: str = ""
    rate_identity_burst: int = 40
    rate_identity_per_s: float = 4.0
    rate_global_burst: int = 400
    rate_global_per_s: float = 40.0
    cors_origins: str = "http://127.0.0.1:5180,http://localhost:5180"

    run_worker: bool = True

    @field_validator("sec_max_rps")
    @classmethod
    def _cap_rps(cls, v: float) -> float:
        # SEC fair-access policy allows at most 10 requests per second.
        if v <= 0:
            raise ValueError("SEC_MAX_RPS must be positive")
        return min(v, 9.0)

    @field_validator("llm_provider", "llm_fallback_provider")
    @classmethod
    def _provider(cls, v: str) -> str:
        v = (v or "none").strip().lower()
        if v not in PROVIDER_NAMES:
            raise ValueError(f"AI_PROVIDER must be one of {', '.join(PROVIDER_NAMES)}")
        return v

    @field_validator("llm_reasoning")
    @classmethod
    def _reasoning(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("low", "medium", "high", "provider_default"):
            raise ValueError("AI_REASONING must be low, medium, high or provider_default")
        return v

    @field_validator("llm_billing")
    @classmethod
    def _billing(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("free", "paid"):
            raise ValueError("AI_BILLING must be free or paid")
        return v

    def secret_values(self) -> list[str]:
        """Every configured secret, for exact-value log redaction."""
        vals = [self.ai_api_key, self.gemini_api_key, self.groq_api_key, self.openrouter_api_key, self.mistral_api_key,
                self.anthropic_api_key, self.api_token, self.session_secret]
        vals += [part.partition(":")[2].strip() for part in (self.api_tokens or "").split(",")]
        return [v for v in vals if v and len(v) >= 8]

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'auditor.db').as_posix()}"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def user_agent_is_default(self) -> bool:
        return self.sec_user_agent == DEFAULT_USER_AGENT

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.cache_dir.mkdir(parents=True, exist_ok=True)
    return s
