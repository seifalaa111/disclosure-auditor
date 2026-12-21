"""Sentence embeddings (local model, CPU). Loaded lazily, once per process."""
from __future__ import annotations

import logging
import os
import threading

import numpy as np

from ..config import get_settings
from ..logging_setup import log

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_model = None
_model_name: str | None = None


class EmbeddingUnavailable(RuntimeError):
    pass


def model_name() -> str:
    return get_settings().embedding_model


def _load():
    global _model, _model_name
    name = model_name()
    with _lock:
        if _model is not None and _model_name == name:
            return _model
        try:
            from sentence_transformers import SentenceTransformer

            try:
                # Prefer the local cache; only reach the network if the model was never downloaded.
                _model = SentenceTransformer(name, device="cpu", local_files_only=True)
            except Exception:  # noqa: BLE001
                _model = SentenceTransformer(name, device="cpu")
        except Exception as exc:  # noqa: BLE001
            raise EmbeddingUnavailable(f"Embedding model {name} could not be loaded: {type(exc).__name__}: {exc}") from exc
        _model_name = name
        log(logger, logging.INFO, "embedding model loaded", model=name)
        return _model


def embed(texts: list[str], batch_size: int = 64) -> np.ndarray:
    """L2-normalized float32 vectors, shape (n, dim)."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    model = _load()
    vecs = model.encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)
    return np.asarray(vecs, dtype=np.float32)


def to_blob(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_blob(b: bytes, dim: int) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32, count=dim)


def claim_text(subject: str, text: str) -> str:
    return f"{subject}: {text}"


os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
