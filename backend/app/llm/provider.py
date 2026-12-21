"""LLM provider contract. The LLM only explains findings the deterministic engine already produced and verified;
it never creates, removes or re-categorises a finding."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Limits:
    max_input_tokens: int
    max_output_tokens: int


@dataclass
class EvidencePassage:
    key: str  # stable id used in the prompt and in returned quotes, e.g. "E1"
    role: str  # earlier | later | context
    label: str
    text: str


@dataclass
class EvidencePackage:
    finding_id: int | None
    category: str
    category_label: str
    title: str
    deterministic_explanation: str
    reasons: list[str]
    numeric: dict[str, Any]
    passages: list[EvidencePassage]


# Why a call failed, independent of the provider. The explain layer decides from this alone whether to retry, try the
# next model in the chain, or stop calling for the rest of a run.
AUTH = "auth"                    # missing, invalid or revoked credentials; permission denied
BILLING = "billing"              # no plan, no credits, spend limit (HTTP 402 style)
QUOTA = "quota"                  # daily/period quota used up: stop until it resets
RATE_LIMITED = "rate_limited"    # short-window limit: wait retry_after_s
UNAVAILABLE = "unavailable"      # overloaded, 5xx, provider down
TIMEOUT = "timeout"
NETWORK = "network"              # connection refused/reset, DNS, dropped connection
MODEL_NOT_FOUND = "model_not_found"  # unknown, retired or not offered to this account
BAD_REQUEST = "bad_request"
REFUSAL = "refusal"              # safety block or model declined
TRUNCATED = "truncated"          # output token limit reached
MALFORMED = "malformed"          # response not parseable as the requested JSON
NOT_CONFIGURED = "not_configured"

RETRYABLE = {RATE_LIMITED, UNAVAILABLE, TIMEOUT, NETWORK}
# Kinds after which another model of the same provider may still work.
TRY_NEXT_MODEL = {UNAVAILABLE, TIMEOUT, NETWORK, MODEL_NOT_FOUND, RATE_LIMITED, QUOTA}
# Kinds that make every further call in a run pointless.
STOP_RUN = {AUTH, BILLING, QUOTA, NOT_CONFIGURED}


@dataclass
class CallResult:
    """Raw outcome of one provider call, before validation."""

    ok: bool
    text: str | None = None
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    stop_reason: str | None = None
    request_id: str | None = None
    error: str | None = None
    error_kind: str | None = None
    retry_after_s: float | None = None
    attempts: int = 1
    extra: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str

    def complete_json(self, *, model: str, system: str, user: str, schema: dict, limits: Limits, fallbacks: bool) -> CallResult: ...


class NoneProvider:
    """Used when AI_PROVIDER=none: explanations stay template-based (rules) and are labelled as such."""

    name = "none"

    def complete_json(self, **_: Any) -> CallResult:
        return CallResult(ok=False, error="AI provider disabled", error_kind=NOT_CONFIGURED)


class UnconfiguredProvider:
    """A provider was chosen but cannot be used (no key, SDK missing). Fails closed without any network call."""

    def __init__(self, name: str, reason: str):
        self.name, self.reason = name, reason

    def complete_json(self, *, model: str = "", **_: Any) -> CallResult:
        return CallResult(ok=False, model=model, error=self.reason, error_kind=NOT_CONFIGURED)
