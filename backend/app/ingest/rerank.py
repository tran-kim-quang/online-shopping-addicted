"""Optional CPU cross-encoder reranker abstractions (Singleton)."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol, runtime_checkable

from app.core.config import Settings, get_settings
from app.core.singleton import SingletonMeta

logger = logging.getLogger(__name__)

DEFAULT_RERANK_MODEL = "BAAI/bge-reranker-v2-m3"
DEFAULT_RERANK_MAX_LENGTH = 512
DEFAULT_RERANK_BATCH_SIZE = 8


@runtime_checkable
class Reranker(Protocol):
    """Protocol implemented by all reranker backends."""

    @property
    def name(self) -> str: ...

    async def score(self, query: str, texts: Sequence[str]) -> list[float]: ...


def _load_cross_encoder(
    model_name: str,
    *,
    max_length: int,
    trust_remote_code: bool,
) -> Any:
    """Lazily import and load a CPU ``CrossEncoder`` model."""
    started = time.monotonic()
    logger.info("Loading local reranker model '%s' on CPU...", model_name)
    from sentence_transformers import CrossEncoder

    model = CrossEncoder(
        model_name,
        device="cpu",
        max_length=max_length,
        trust_remote_code=trust_remote_code,
    )
    elapsed = round(time.monotonic() - started, 2)
    logger.info("Loaded local reranker model '%s' in %.2fs.", model_name, elapsed)
    return model


class NullReranker:
    """No-op reranker used when ``RERANK_BACKEND=none``."""

    @property
    def name(self) -> str:
        return "none"

    async def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return []


class LocalCrossEncoderReranker(metaclass=SingletonMeta):
    """Process-wide singleton CPU reranker powered by ``sentence-transformers`` CrossEncoder."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        max_length: int | None = None,
        trust_remote_code: bool | None = None,
        batch_size: int = DEFAULT_RERANK_BATCH_SIZE,
        loader: Callable[..., Any] | None = None,
    ) -> None:
        try:
            settings = get_settings()
        except Exception:
            settings = None

        self._model_name: str = (
            model_name
            if model_name is not None
            else (settings.RERANK_MODEL_NAME if settings is not None else DEFAULT_RERANK_MODEL)
        )
        self._max_length: int = max(
            1,
            max_length
            if max_length is not None
            else (
                settings.RERANK_MAX_LENGTH if settings is not None else DEFAULT_RERANK_MAX_LENGTH
            ),
        )
        self._trust_remote_code: bool = (
            trust_remote_code
            if trust_remote_code is not None
            else (settings.RERANK_TRUST_REMOTE_CODE if settings is not None else False)
        )
        self._batch_size: int = max(1, batch_size)
        self._loader: Callable[..., Any] | None = loader
        self._model: Any = None
        self._sync_lock = threading.Lock()
        self._async_lock = asyncio.Lock()

    def configure(
        self,
        *,
        model_name: str | None = None,
        max_length: int | None = None,
        trust_remote_code: bool | None = None,
        batch_size: int | None = None,
        loader: Callable[..., Any] | None = None,
    ) -> None:
        """Update reranker configuration; resets loaded model if model parameters changed."""
        with self._sync_lock:
            if model_name is not None and model_name != self._model_name:
                self._model_name = model_name
                self._model = None
            if max_length is not None:
                eff_max_len = max(1, max_length)
                if eff_max_len != self._max_length:
                    self._max_length = eff_max_len
                    self._model = None
            if trust_remote_code is not None and trust_remote_code != self._trust_remote_code:
                self._trust_remote_code = trust_remote_code
                self._model = None
            if batch_size is not None:
                self._batch_size = max(1, batch_size)
            if loader is not None:
                self._loader = loader

    @property
    def name(self) -> str:
        return self._model_name

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _load_model_sync(self) -> Any:
        with self._sync_lock:
            if self._model is None:
                load_fn = self._loader if self._loader is not None else _load_cross_encoder
                self._model = load_fn(
                    self._model_name,
                    max_length=self._max_length,
                    trust_remote_code=self._trust_remote_code,
                )
            return self._model

    async def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        async with self._async_lock:
            if self._model is None:
                await asyncio.to_thread(self._load_model_sync)
        return self._model

    async def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """Score ``(query, text)`` pairs on CPU in a background thread."""
        if not texts:
            return []
        model = await self._ensure_model()
        pairs = [(query, text) for text in texts]
        raw_scores = await asyncio.to_thread(model.predict, pairs, batch_size=self._batch_size)
        if hasattr(raw_scores, "tolist"):
            raw_scores = raw_scores.tolist()
        return [float(val) for val in raw_scores]


def get_reranker(settings: Settings | None = None) -> Reranker:
    """Return the configured :class:`Reranker` according to ``RERANK_BACKEND``."""
    active_settings = settings if settings is not None else get_settings()
    backend = active_settings.RERANK_BACKEND.strip().lower()

    if backend == "none":
        return NullReranker()

    if backend == "local":
        reranker = LocalCrossEncoderReranker()
        reranker.configure(
            model_name=active_settings.RERANK_MODEL_NAME,
            max_length=active_settings.RERANK_MAX_LENGTH,
            trust_remote_code=active_settings.RERANK_TRUST_REMOTE_CODE,
        )
        return reranker

    raise ValueError(
        f"Unsupported RERANK_BACKEND '{active_settings.RERANK_BACKEND}'. "
        "Expected one of: none, local."
    )
