"""Runtime settings an analyst may change from the UI (stored in app_settings), layered over environment settings.
Only the keys below are accepted, each with a type and range. Secrets are never accepted or returned."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from .config import PROVIDER_NAMES, Settings, get_settings
from .models import AppSetting

_MODEL_RE = re.compile(r"^[A-Za-z0-9~][A-Za-z0-9._:/\-]{0,120}$")
MODEL_KEYS = ("llm_model_strong", "llm_model_cheap")


def _num(lo, hi, kind):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("must be a number")
        v = kind(v)
        if kind is int and v != v // 1:
            raise ValueError("must be a whole number")
        if not lo <= v <= hi:
            raise ValueError(f"must be between {lo} and {hi}")
        return v
    return check


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


def _choice(*opts):
    def check(v):
        if v not in opts:
            raise ValueError(f"must be one of {', '.join(opts)}")
        return v
    return check


def _model(v):
    """Shape only; whether the model belongs to the provider is checked in validate() against the target provider."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("must be a model id, a comma-separated fallback list, or null to use the provider default")
    parts = [x.strip() for x in v.split(",") if x.strip()]
    if not parts or len(parts) > 4 or not all(_MODEL_RE.match(x) for x in parts):
        raise ValueError("must be one to four model ids separated by commas")
    return ",".join(parts)


EDITABLE = {
    # engine defaults for new runs (an investigation's own config still wins)
    "change_threshold": ("engine", _num(0.005, 0.5, float), "Relative change that counts as a material change (0.05 = 5 percent)"),
    "point_threshold": ("engine", _num(0.1, 10.0, float), "Change in percentage points that counts as material for rates"),
    "use_nli": ("engine", _bool, "Use the local NLI model as a second check for wording contradictions"),
    # LLM explanation layer
    "llm_provider": ("settings", _choice(*PROVIDER_NAMES), "AI provider for advisory explanations (none keeps rules-based explanations only)"),
    "llm_model_strong": ("settings", _model, "Model chain for potential contradictions and numerical inconsistencies (null = provider default)"),
    "llm_model_cheap": ("settings", _model, "Model chain for the other categories (null = provider default)"),
    "llm_fallback_provider": ("settings", _choice(*PROVIDER_NAMES), "Second provider tried when the first is overloaded, slow or out of quota"),
    "llm_deadline_s": ("settings", _num(5, 300, float), "Longest an explanation may take, across retries and fallbacks (seconds)"),
    "llm_reasoning": ("settings", _choice("low", "medium", "high", "provider_default"), "Reasoning effort requested from models that support it"),
    "llm_auto_explain": ("settings", _bool, "Explain findings automatically after each run (otherwise only on request)"),
    "llm_billing": ("settings", _choice("free", "paid"), "free records cost as 0; paid estimates cost from published prices"),
    "llm_max_input_tokens": ("settings", _num(500, 100_000, int), "Input token limit per explanation"),
    "llm_max_output_tokens": ("settings", _num(256, 32_000, int), "Output token limit per explanation"),
    "llm_max_calls_per_run": ("settings", _num(0, 500, int), "Maximum explanation calls per run"),
}


def overrides(session: Session) -> dict[str, Any]:
    rows = session.query(AppSetting).filter(AppSetting.key.in_(list(EDITABLE))).all()
    return {r.key: r.value for r in rows}


def validate(changes: dict[str, Any], current: Settings | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    ok, errors = {}, {}
    for k, v in changes.items():
        if k not in EDITABLE:
            errors[k] = "not an editable setting"
            continue
        if v is None:  # null clears the override for any setting; save() deletes the stored row
            ok[k] = None
            continue
        try:
            ok[k] = EDITABLE[k][1](v)
        except ValueError as exc:
            errors[k] = str(exc)
    if current is not None and not errors:
        from .llm.registry import SPECS

        provider = ok.get("llm_provider") or current.llm_provider
        spec = SPECS.get(provider)
        for k in MODEL_KEYS:
            value = ok[k] if k in ok else getattr(current, k)
            if spec is None or not value:
                continue
            bad = [m for m in value.split(",") if not spec.model_ok(m.strip())]
            if bad:
                where = "" if k in ok else " (stored earlier; set it to null or to a model of the new provider in the same request)"
                errors[k] = f"{', '.join(bad)} is not a {spec.label} model{where}"
    return ok, errors


def save(session: Session, changes: dict[str, Any]) -> None:
    for k, v in changes.items():
        row = session.get(AppSetting, k)
        if v is None:  # null clears the override: the environment / provider default applies again
            if row is not None:
                session.delete(row)
        elif row is None:
            session.add(AppSetting(key=k, value=v))
        else:
            row.value = v
    session.commit()


def effective_settings(session: Session, base: Settings | None = None) -> Settings:
    base = base or get_settings()
    upd = {k: v for k, v in overrides(session).items() if EDITABLE[k][0] == "settings"}
    return base.model_copy(update=upd) if upd else base


def engine_defaults(session: Session) -> dict[str, Any]:
    return {k: v for k, v in overrides(session).items() if EDITABLE[k][0] == "engine"}


def describe(session: Session, base: Settings | None = None) -> dict:
    eff = effective_settings(session, base)
    from .engine.run import default_config

    engine = default_config(engine_defaults(session))
    ov = overrides(session)
    items = []
    for k, (scope, _, label) in EDITABLE.items():
        value = engine.get(k) if scope == "engine" else getattr(eff, k)
        items.append({"key": k, "value": value, "label": label, "scope": scope, "overridden": k in ov})
    from .llm import registry

    return {"items": items,
            "secrets": {"anthropic_api_key_configured": bool(eff.anthropic_api_key), "api_token_configured": bool(eff.api_token or eff.api_tokens),
                        **{f"{n}_api_key_configured": bool(getattr(eff, f"{n}_api_key")) for n in ("gemini", "groq", "openrouter", "mistral")}},
            "ai": registry.describe(eff),
            "fixed": {"embedding_model": eff.embedding_model, "nli_model": eff.nli_model, "sec_max_rps": eff.sec_max_rps,
                      "sec_user_agent_is_default": eff.sec_user_agent == base_default_ua()}}


def base_default_ua() -> str:
    from .config import DEFAULT_USER_AGENT

    return DEFAULT_USER_AGENT
