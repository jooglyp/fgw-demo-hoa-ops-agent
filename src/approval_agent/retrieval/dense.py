"""Dense embedders.

``HashingEmbedder`` is a deterministic test double. It hashes words and
character trigrams into a fixed vector, so it captures spelling overlap and
nothing about meaning. Results obtained with it are contract tests only.

``FastEmbedEmbedder`` runs a real open embedding model locally through ONNX.
It needs the ``local-model`` extra and a one-time download (``make model-bootstrap``).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Protocol

import numpy as np

from .text import tokenize

EMBED_MODEL_ID = "BAAI/bge-small-en-v1.5"  # fastembed serves a quantised ONNX export of this model
EMBED_MODEL_LICENSE = "MIT"


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


def _bucket(token: str, dim: int) -> tuple[int, float]:
    h = hashlib.blake2b(token.encode(), digest_size=8).digest()
    return int.from_bytes(h[:4], "little") % dim, 1.0 if h[4] & 1 else -1.0


class HashingEmbedder:
    name = "hashing-512 (test double)"

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in tokenize(text):
                idx, sign = _bucket("w:" + word, self.dim)
                out[row, idx] += sign
                padded = f"#{word}#"
                for i in range(len(padded) - 2):
                    idx, sign = _bucket("g:" + padded[i : i + 3], self.dim)
                    out[row, idx] += 0.5 * sign
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1.0, norms)


class FastEmbedEmbedder:
    def __init__(self, cache_dir: Path, model_id: str = EMBED_MODEL_ID) -> None:
        from fastembed import TextEmbedding  # pyright: ignore[reportMissingImports]

        self.name = model_id
        self._model = TextEmbedding(
            model_name=model_id, cache_dir=str(cache_dir), local_files_only=_offline()
        )

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = np.asarray(list(self._model.embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1.0, norms)


def _offline() -> bool:
    import os

    return os.environ.get("HF_HUB_OFFLINE") == "1"


def make_embedder(kind: str, cache_dir: Path) -> Embedder:
    if kind == "hashing":
        return HashingEmbedder()
    if kind == "fastembed":
        return FastEmbedEmbedder(cache_dir)
    raise ValueError(f"unknown embedder: {kind}")
