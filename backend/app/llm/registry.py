"""Provider registry: which AI providers exist, their default model chains per task tier, how their credentials are
found, and which model names belong to them. Business logic (app/llm/explain.py, the engine, the API, the UI) only
sees a provider name and a CallResult; switching providers is configuration.

Tasks and who does them (see docs/AI_PROVIDER_EVALUATION.md section 5): claim extraction, claim classification,
numeric comparison, alignment and categorisation are deterministic code and never call a model. The model layer only
drafts advisory explanations of findings the engine already produced: the "strong" tier for potential contradictions
and numerical inconsistencies, the "cheap" tier for every other category."""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

from ..config import Settings
from .provider import CallResult, Limits, LLMProvider, NoneProvider, UnconfiguredProvider

TASKS = {
    "claim_extraction": "deterministic",
    "claim_classification": "deterministic",
    "numeric_comparison": "deterministic",
    "alignment": "deterministic",
    "categorisation": "deterministic",
    "evidence_validation": "deterministic",
    "explain_contradiction": "strong",
    "explain_other": "cheap",
}


# Model id prefixes that belong to one provider's own API (OpenRouter and Ollama names use "vendor/model" or tags).
OWN_PREFIXES = {
    "gemini": ("gemini-",),
    "anthropic": ("claude-",),
    "mistral": ("mistral-", "ministral-", "magistral-", "codestral-", "open-mistral", "pixtral-"),
}


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    label: str
    key_attr: str | None  # Settings attribute holding the credential; None = no key needed
    strong: tuple[str, ...]
    cheap: tuple[str, ...]
    model_re: str
    verified: str  # what was verified live, for the UI and docs
    data_note: str

    def model_ok(self, model: str) -> bool:
        m = model or ""
        if not re.fullmatch(self.model_re, m):
            return False
        # A broad pattern (Groq, Ollama) must still not accept another provider's own model family.
        return not any(m.startswith(p) for owner, prefixes in OWN_PREFIXES.items() if owner != self.name for p in prefixes)


SPECS: dict[str, ProviderSpec] = {
    "gemini": ProviderSpec(
        "gemini", "Google Gemini (AI Studio)", "gemini_api_key",
        # The strong chain ends with the cheap model: on 2026-12-21 both strong models returned 503 (high demand) for
        # minutes at a time, and a cheaper verified explanation is better than none.
        strong=("gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite"), cheap=("gemini-3.5-flash-lite", "gemini-flash-lite-latest"),
        model_re=r"(gemini|gemma)-[a-z0-9.\-]{1,60}",
        verified="live 2026-12-21: structured JSON, usage, invalid key, overload and retired-model errors",
        data_note="Free tier: Google may use prompts and responses to improve its products, with human review. Only public SEC text and engine output are sent."),
    "groq": ProviderSpec(
        "groq", "Groq", "groq_api_key",
        strong=("openai/gpt-oss-120b",), cheap=("openai/gpt-oss-20b",),
        model_re=r"[a-z0-9][a-z0-9._\-]{0,40}(/[a-z0-9][a-z0-9._\-]{0,60})?",
        verified="live 2026-12-21: strict json_schema on gpt-oss-120b and -20b, usage, rate-limit headers, invalid key",
        data_note="Groq does not retain inference inputs by default (may log up to 30 days for abuse or reliability investigations)."),
    "openrouter": ProviderSpec(
        "openrouter", "OpenRouter", "openrouter_api_key",
        strong=("z-ai/glm-5.3:free",), cheap=("nvidia/nemotron-3.5-super-vl:free",),
        model_re=r"~?[a-z0-9][a-z0-9._\-]{0,40}/[a-z0-9][a-z0-9._\-]{0,80}(:[a-z]+)?",
        verified="not verified live: no OpenRouter key; free model ids taken from the public model list on 2026-12-21",
        data_note="Routing and retention depend on the upstream provider; free models may be served by providers that log prompts. Set the training opt-out in OpenRouter settings."),
    "mistral": ProviderSpec(
        "mistral", "Mistral", "mistral_api_key",
        strong=("mistral-medium-latest",), cheap=("mistral-small-latest",),
        model_re=r"(mistral|ministral|magistral|codestral|open-mistral|pixtral)[a-z0-9.\-]{0,40}",
        verified="partly: the key authenticates but has no plan (HTTP 402 billing_no_api_budget_configured), so no generation was verified",
        data_note="Depends on the Mistral plan; not verified (documentation site unreachable on 2026-12-21)."),
    "ollama": ProviderSpec(
        "ollama", "Ollama (local)", None,
        strong=("llama3.1:8b",), cheap=("llama3.1:8b",),
        model_re=r"[a-z0-9][a-z0-9._\-/]{0,80}(:[a-z0-9._\-]{1,40})?",
        verified="not verified live: Ollama is not installed on the development machine",
        data_note="Runs locally; nothing leaves the machine."),
    "anthropic": ProviderSpec(
        "anthropic", "Anthropic (optional, paid)", "anthropic_api_key",
        strong=("claude-opus-5-5",), cheap=("claude-haiku-5-5",),
        model_re=r"claude-[a-z0-9][a-z0-9.\-]{2,60}",
        verified="not verified live: no Anthropic credentials",
        data_note="Paid API; see Anthropic's commercial terms."),
}


def api_key(settings: Settings, name: str) -> str | None:
    spec = SPECS.get(name)
    if spec is None or spec.key_attr is None:
        return None
    return getattr(settings, spec.key_attr, None) or settings.ai_api_key


def availability(settings: Settings) -> tuple[bool, str | None]:
    """Can the configured provider be called? Decided without any network call."""
    name = settings.llm_provider
    if name == "none":
        return False, "No AI provider is configured (AI_PROVIDER=none); rules-based explanations are shown"
    spec = SPECS[name]
    if spec.key_attr and not api_key(settings, name):
        env = spec.key_attr.upper()
        return False, f"{spec.label} is selected but {env} is not set"
    if name == "anthropic":
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False, "The anthropic package is not installed"
    return True, None


def models_for(settings: Settings, tier: str) -> tuple[list[str], list[str]]:
    """(model chain to try in order, overrides ignored because they belong to another provider)."""
    name = settings.llm_provider
    if name == "none":
        return [], []
    spec = SPECS[name]
    raw = settings.ai_model or (settings.llm_model_strong if tier == "strong" else settings.llm_model_cheap)
    chosen, ignored = [], []
    for m in [x.strip() for x in (raw or "").split(",") if x.strip()]:
        (chosen if spec.model_ok(m) else ignored).append(m)
    defaults = spec.strong if tier == "strong" else spec.cheap
    return (chosen or list(defaults)), ignored


def build(settings: Settings, name: str | None = None, transport=None, sleep: Callable[[float], None] | None = None) -> LLMProvider:
    name = name or settings.llm_provider
    if name == "none":
        return NoneProvider()
    ok, reason = availability(settings.model_copy(update={"llm_provider": name}))
    if not ok:
        return UnconfiguredProvider(name, reason or "unavailable")
    common = dict(timeout_s=settings.llm_timeout_s, max_retries=settings.llm_max_retries, max_retry_wait_s=settings.llm_max_retry_wait_s,
                  reasoning=settings.llm_reasoning, transport=transport)
    if sleep is not None:
        common["sleep"] = sleep
    key = api_key(settings, name)
    if name == "gemini":
        from .gemini_provider import GeminiProvider

        return GeminiProvider(key, **common)
    if name in ("groq", "openrouter", "mistral"):
        from .openai_compat_provider import GroqProvider, MistralProvider, OpenRouterProvider

        cls = {"groq": GroqProvider, "openrouter": OpenRouterProvider, "mistral": MistralProvider}[name]
        return cls(key, **common)
    if name == "ollama":
        from .ollama_provider import OllamaProvider

        return OllamaProvider(None, base_url=settings.ollama_base_url, **common)
    from .anthropic_provider import AnthropicProvider

    return AnthropicProvider(api_key=key, timeout_s=settings.llm_timeout_s, max_retries=settings.llm_max_retries)


def complete_with_chain(provider: LLMProvider, models: list[str], *, system: str, user: str, schema: dict, limits: Limits,
                        fallbacks: bool, deadline: float | None = None) -> CallResult:
    """Try each model in order; move to the next one only for failures another model can avoid, and never past the
    deadline (a time.monotonic() value)."""
    from .provider import TIMEOUT, TRY_NEXT_MODEL

    tried: list[str] = []
    res = CallResult(ok=False, error="no model configured", error_kind="not_configured")
    for m in models:
        if deadline is not None and deadline - time.monotonic() < 2.0:
            if tried:
                res.error = f"{res.error}; time limit reached before trying {m}"
            else:
                res = CallResult(ok=False, model=m, error="time limit reached", error_kind=TIMEOUT)
            break
        kw = {"deadline": deadline} if getattr(provider, "supports_deadline", False) else {}
        res = provider.complete_json(model=m, system=system, user=user, schema=schema, limits=limits, fallbacks=fallbacks, **kw)
        tried.append(m)
        if res.ok or res.error_kind not in TRY_NEXT_MODEL:
            break
    res.extra = {**(res.extra or {}), "models_tried": tried}
    STATUS.note(provider.name, res)
    return res


class _Status:
    """Last outcome per provider in this process, for /api/health and the UI's AI-availability banner."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last: dict[str, dict] = {}

    def note(self, name: str, res: CallResult) -> None:
        with self._lock:
            self._last[name] = {"ok": res.ok, "error_kind": res.error_kind, "error": None if res.ok else (res.error or "")[:200],
                                "model": res.model, "at": time.time(), "retry_after_s": res.retry_after_s}

    def get(self, name: str) -> dict | None:
        with self._lock:
            v = self._last.get(name)
            return dict(v) if v else None

    def clear(self) -> None:
        with self._lock:
            self._last.clear()


STATUS = _Status()


def describe(settings: Settings) -> dict:
    ok, reason = availability(settings)
    name = settings.llm_provider
    strong, ign_s = models_for(settings, "strong")
    cheap, ign_c = models_for(settings, "cheap")
    out = {"provider": name, "available": ok, "reason": reason, "models": {"strong": strong, "cheap": cheap},
           "ignored_model_overrides": sorted(set(ign_s + ign_c)), "billing": settings.llm_billing, "auto_explain": settings.llm_auto_explain,
           "fallback_provider": settings.llm_fallback_provider if settings.llm_fallback_provider != name else "none",
           "fallback_available": settings.llm_fallback_provider not in ("none", name)
                                 and availability(settings.model_copy(update={"llm_provider": settings.llm_fallback_provider}))[0],
           "deadline_s": settings.llm_deadline_s,
           "last_call": STATUS.get(name), "tasks": TASKS,
           "providers": [{"name": s.name, "label": s.label, "key_configured": bool(api_key(settings, s.name)) if s.key_attr else None,
                          "verified": s.verified, "data_note": s.data_note} for s in SPECS.values()]}
    last = out["last_call"]
    if ok and last and not last["ok"] and last["error_kind"] in ("auth", "billing", "quota", "not_configured"):
        out["degraded"] = f"Last call failed ({last['error_kind']}): {last['error']}"
    return out
