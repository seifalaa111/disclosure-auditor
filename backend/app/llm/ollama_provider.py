"""Local models through Ollama's /api/chat with a JSON schema in `format` (Ollama API docs). Nothing leaves the
machine. Not verified live here: Ollama is not installed on the development machine."""
from __future__ import annotations

import httpx

from .http_provider import HttpJsonProvider, body_json, short
from .provider import BAD_REQUEST, MALFORMED, MODEL_NOT_FOUND, TRUNCATED, UNAVAILABLE, CallResult, Limits


class OllamaProvider(HttpJsonProvider):
    name = "ollama"
    base_url = "http://127.0.0.1:11434"

    def build_request(self, model: str, system: str, user: str, schema: dict, limits: Limits) -> tuple[str, dict, dict]:
        body = {"model": model, "stream": False, "format": schema,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"num_predict": limits.max_output_tokens, "temperature": 0, "num_ctx": max(4096, limits.max_input_tokens + limits.max_output_tokens)}}
        return f"{self.base_url}/api/chat", {}, body

    def parse(self, resp: httpx.Response, model: str) -> CallResult:
        data = body_json(resp)
        if resp.status_code != 200:
            msg = short(data.get("error") or data.get("_text"))
            kind = MODEL_NOT_FOUND if resp.status_code == 404 or "not found" in msg.lower() else (UNAVAILABLE if resp.status_code >= 500 else BAD_REQUEST)
            return CallResult(ok=False, model=model, error=f"HTTP {resp.status_code}: {msg}", error_kind=kind)
        base = dict(model=data.get("model") or model, input_tokens=data.get("prompt_eval_count") or 0, output_tokens=data.get("eval_count") or 0)
        if data.get("done_reason") == "length":
            return CallResult(ok=False, error="output token limit reached before the JSON was complete", error_kind=TRUNCATED, stop_reason="length", **base)
        text = (data.get("message") or {}).get("content")
        if not text or not text.strip():
            return CallResult(ok=False, error="no text in response", error_kind=MALFORMED, **base)
        return CallResult(ok=True, text=text, stop_reason=data.get("done_reason"), **base)
