"""Local SentenceTransformer inference and a deterministic lexical fallback."""

import hashlib
import logging
import os
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.preprocessing import normalize
from sqlalchemy import select

from backend.app.models import EmbeddingCache

LOGGER = logging.getLogger(__name__)
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FALLBACK = "fallback/hash-word-char-v1"
NORMALIZER = "nfkc-casefold-v1"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def normalize_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def units(vectors):
    return normalize(np.asarray(vectors, dtype=np.float32))


def tokens(text: str):
    # Python's word character class excludes combining marks used in Hindi.
    word = []
    for character in text:
        if unicodedata.category(character)[0] in "LMN":
            word.append(character)
        elif word:
            yield "".join(word)
            word.clear()
    if word:
        yield "".join(word)


@lru_cache(maxsize=2)
def _sentence_model(source: str, revision: str):
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(
            source, revision=None if Path(source).is_dir() else revision,
            device="cpu", local_files_only=True, trust_remote_code=False,
        ), None
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        LOGGER.warning("MiniLM unavailable (%s). Using lexical hash embeddings.", type(exc).__name__)
        return None, exc


@lru_cache(maxsize=2)
def _local_version(source: str) -> str:
    """Version a local snapshot against actual files rather than its directory name."""
    path = Path(source)
    fingerprint = hashlib.sha256()
    for item in sorted(path.rglob("*")):
        if item.is_file() and (
            item.suffix in {".json", ".txt", ".safetensors"}
            or item.name == "pytorch_model.bin"
        ):
            fingerprint.update(item.relative_to(path).as_posix().encode())
            with item.open("rb") as source_file:
                for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                    fingerprint.update(chunk)
    return fingerprint.hexdigest()


class Embedder:
    def __init__(self):
        source = os.getenv("ROOTSIGNAL_EMBEDDING_MODEL", MODEL)
        revision = os.getenv("ROOTSIGNAL_EMBEDDING_REVISION", REVISION)
        mode = os.getenv("ROOTSIGNAL_EMBEDDING_MODE", "auto")
        if mode not in {"auto", "hash", "minilm"}:
            raise ValueError("ROOTSIGNAL_EMBEDDING_MODE must be auto, minilm or hash")
        self.model, load_error = (None, None) if mode == "hash" else _sentence_model(source, revision)
        if self.model is None and mode == "minilm":
            raise RuntimeError("The required local SentenceTransformer model is unavailable") from load_error
        self.name = FALLBACK
        if self.model is not None:
            version = _local_version(source) if Path(source).is_dir() else revision
            self.name = f"sentence-transformer/{'local' if Path(source).is_dir() else source}@{version}"
        self.namespace = f"{self.name}/{NORMALIZER}"
        self.tag = digest(self.namespace)[:20]

    def encode(self, texts: list[str]):
        return self._encode_normalized([normalize_text(text) for text in texts])

    def _encode_normalized(self, texts: list[str]):
        if self.model is not None:
            return self.model.encode(
                texts, batch_size=32, show_progress_bar=False, normalize_embeddings=True,
            )
        words = HashingVectorizer(
            tokenizer=list_tokens, token_pattern=None, lowercase=False,
            ngram_range=(1, 2), n_features=768, alternate_sign=False, dtype=np.float32,
        ).transform(texts)
        characters = HashingVectorizer(
            analyzer="char", lowercase=False, ngram_range=(3, 5),
            n_features=1280, alternate_sign=False, dtype=np.float32,
        ).transform(texts)
        return units(np.concatenate((words.toarray(), characters.toarray()), axis=1))

    def cached(self, session, texts: list[str], *, persist: bool = False):
        normalized = [normalize_text(text) for text in texts]
        keys = [f"{self.namespace}:{digest(text)}" for text in normalized]
        unique = dict(zip(keys, normalized))
        vectors = {}
        distinct = list(unique)
        for start in range(0, len(distinct), 450):
            batch = distinct[start:start + 450]
            rows = session.scalars(select(EmbeddingCache).where(EmbeddingCache.cache_key.in_(batch)))
            vectors.update((row.cache_key, row.vector) for row in rows)
        missing = [key for key in unique if key not in vectors]
        if missing:
            computed = self._encode_normalized([unique[key] for key in missing])
            vectors.update((key, vector.tolist()) for key, vector in zip(missing, computed))
            if persist:
                session.add_all(EmbeddingCache(cache_key=key, vector=vectors[key]) for key in missing)
        return np.asarray([vectors[key] for key in keys], dtype=np.float32)


def list_tokens(text: str) -> list[str]:
    return list(tokens(text))
