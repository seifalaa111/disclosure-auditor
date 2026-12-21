"""JSON structured logging with secret redaction."""
from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone

_SECRET_KEYS = re.compile(r"(api[_-]?key|token|secret|authorization|password)", re.I)
_SECRET_VALUES = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{8,}|sk-or-[A-Za-z0-9_\-]{8,}|gsk_[A-Za-z0-9]{8,}|AIza[A-Za-z0-9_\-]{20,}|"
                            r"Bearer\s+[A-Za-z0-9._\-]{8,}|x-goog-api-key[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9._\-]{8,})", re.I)
_EXACT: list[str] = []  # every configured secret value, longest first


def register_secrets(values: list[str]) -> None:
    """Redact these exact strings wherever they appear (keys whose shape no pattern knows, e.g. new Gemini keys)."""
    for v in values:
        if v and len(v) >= 8 and v not in _EXACT:
            _EXACT.append(v)
    _EXACT.sort(key=len, reverse=True)


def redact(value: object) -> object:
    if isinstance(value, str):
        for secret in _EXACT:
            if secret in value:
                value = value.replace(secret, "[REDACTED]")
        return _SECRET_VALUES.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if _SECRET_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
        }
        extra = getattr(record, "data", None)
        if extra:
            payload["data"] = redact(extra)
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(getattr(h, "_auditor", False) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    handler._auditor = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)


def log(logger: logging.Logger, level: int, msg: str, **data: object) -> None:
    logger.log(level, msg, extra={"data": data} if data else None)
