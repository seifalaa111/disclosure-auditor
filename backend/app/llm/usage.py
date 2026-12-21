"""Token usage and cost estimates. Estimates are for budgeting, not billing.

With AI_BILLING=free (the default; free tiers and local models) the cost is recorded as 0 and the tokens are still
counted, because free tiers are limited by tokens and requests. With AI_BILLING=paid the published per-million-token
prices below are used; a model without a listed price gets no estimate (None) rather than a guess."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import ModelUsage
from .provider import CallResult

# (provider, model): (input, output) USD per 1M tokens, as read from each provider's pricing page.
PRICES = {
    ("anthropic", "claude-opus-5-5"): (4.00, 20.00),  # Anthropic list, cached 2026-11-03
    ("anthropic", "claude-sonnet-5-5"): (2.00, 10.00),
    ("anthropic", "claude-haiku-5-5"): (0.10, 0.50),  # prompts up to 100K tokens
    ("gemini", "gemini-helium"): (1.50, 7.50),  # ai.google.dev pricing, read 2026-12-21
    ("gemini", "gemini-3.8-flash"): (0.75, 3.75),  # through 2026-12-31; 1.50 / 7.50 from 2027-01-01
    ("gemini", "gemini-3.5-flash-lite"): (0.30, 2.50),
    ("groq", "openai/gpt-oss-120b"): (0.33, 0.71),  # console.groq.com models page, read 2026-12-21
    ("groq", "openai/gpt-oss-20b"): (0.17, 0.36),
}


def estimate_cost(provider: str, model: str, input_tokens: int, output_tokens: int, settings: Settings | None = None) -> float | None:
    settings = settings or get_settings()
    if provider == "ollama" or settings.llm_billing == "free" or model.endswith(":free"):
        return 0.0
    price = PRICES.get((provider, model))
    if price is None:
        return None
    return round(input_tokens / 1e6 * price[0] + output_tokens / 1e6 * price[1], 6)


def record(session: Session, provider: str, task: str, res: CallResult, settings: Settings | None = None, run_id=None, finding_id=None,
           error: str | None = None) -> ModelUsage:
    cost = estimate_cost(provider, res.model or "", res.input_tokens, res.output_tokens, settings)
    row = ModelUsage(run_id=run_id, finding_id=finding_id, provider=provider, model=(res.model or "unknown")[:80], task=task,
                     input_tokens=res.input_tokens, output_tokens=res.output_tokens, cost_usd_estimate=cost,
                     error_kind=None if (res.ok and error is None) else (res.error_kind or "validation"),
                     latency_ms=res.latency_ms, success=res.ok and error is None,
                     error=((error or res.error or "")[:1000] or None) if not (res.ok and error is None) else None)
    session.add(row)
    return row
