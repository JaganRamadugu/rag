"""Hybrid FAISS + BM25 vector store with fastembed dense embeddings."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi

try:
    import faiss  # type: ignore
    FAISS_AVAILABLE = True
except (ImportError, OSError):
    faiss = None  # type: ignore
    FAISS_AVAILABLE = False

from app.rag.chunker import DocumentChunk, load_and_chunk_directory

TOKEN_RE = re.compile(r"[a-z0-9_.-]+")
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "of", "on", "or", "that",
    "the", "this", "to", "was", "what", "when", "where", "which", "who",
    "why", "will", "with",
}


def _tokenize(text: str) -> list[str]:
    """Tokenize text while preserving error codes/flags and filtering stop words."""
    return [
        tok
        for tok in TOKEN_RE.findall(text.lower())
        if len(tok) > 1 and tok not in STOP_WORDS
    ]


@dataclass(frozen=True)
class RetrievedChunk:
    """A retrieved chunk with dense, lexical, and hybrid scores."""

    chunk: DocumentChunk
    score: float
    dense_score: float
    bm25_score: float

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk.chunk_id,
            "source": self.chunk.source,
            "section": self.chunk.section,
            "text": self.chunk.text,
            "score": round(self.score, 4),
            "dense_score": round(self.dense_score, 4),
            "bm25_score": round(self.bm25_score, 4),
        }


class HybridVectorStore:
    """Manages FAISS (or NumPy fallback) dense indexing, BM25 lexical scoring, and disk persistence."""

    def __init__(
        self,
        docs_dir: Path,
        storage_dir: Path,
        embedding_model: str = "BAAI/bge-small-en-v1.5",
        chunk_size: int = 650,
        chunk_overlap: int = 100,
        model_cache_dir: Path | None = None,
    ) -> None:
        self.docs_dir = docs_dir
        self.storage_dir = storage_dir
        self.embedding_model_name = embedding_model
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.model_cache_dir = model_cache_dir or (storage_dir / "model_cache")

        self._lock = threading.RLock()
        self._embedder: TextEmbedding | None = None
        self._index: object | None = None
        self._vectors: np.ndarray | None = None
        self._chunks: list[DocumentChunk] = []
        self._bm25: BM25Okapi | None = None
        self._corpus_hash: str = ""

    @property
    def index_file(self) -> Path:
        return self.storage_dir / "index.faiss"

    @property
    def vectors_file(self) -> Path:
        return self.storage_dir / "embeddings.npy"

    @property
    def meta_file(self) -> Path:
        return self.storage_dir / "chunks.json"

    def _get_embedder(self) -> TextEmbedding:
        if self._embedder is None:
            self.model_cache_dir.mkdir(parents=True, exist_ok=True)
            self._embedder = TextEmbedding(
                model_name=self.embedding_model_name,
                cache_dir=str(self.model_cache_dir),
            )
        return self._embedder

    def _embed_texts(self, texts: Iterable[str]) -> np.ndarray:
        embedder = self._get_embedder()
        vectors = np.array(list(embedder.embed(list(texts))), dtype=np.float32)
        if vectors.size == 0:
            return vectors
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return (vectors / norms).astype(np.float32)

    def _has_loaded_vectors(self) -> bool:
        if FAISS_AVAILABLE:
            return self._index is not None
        return self._vectors is not None

    def ensure_loaded(self, force_rebuild: bool = False) -> None:
        """Load persisted vector index if corpus hash matches, otherwise build & save."""
        with self._lock:
            chunks, corpus_hash = load_and_chunk_directory(
                self.docs_dir,
                chunk_size=self.chunk_size,
                chunk_overlap=self.chunk_overlap,
            )

            if (
                not force_rebuild
                and self._has_loaded_vectors()
                and self._corpus_hash == corpus_hash
            ):
                return

            if not force_rebuild and self.meta_file.exists():
                try:
                    meta = json.loads(self.meta_file.read_text(encoding="utf-8"))
                    if (
                        meta.get("corpus_hash") == corpus_hash
                        and meta.get("embedding_model") == self.embedding_model_name
                    ):
                        loaded_chunks = [
                            DocumentChunk.from_dict(item) for item in meta.get("chunks", [])
                        ]
                        if FAISS_AVAILABLE and self.index_file.exists():
                            loaded_index = faiss.read_index(str(self.index_file))
                            if loaded_index.ntotal == len(loaded_chunks):
                                self._chunks = loaded_chunks
                                self._index = loaded_index
                                self._corpus_hash = corpus_hash
                                self._rebuild_bm25()
                                return
                        elif not FAISS_AVAILABLE and self.vectors_file.exists():
                            loaded_vectors = np.load(str(self.vectors_file))
                            if loaded_vectors.shape[0] == len(loaded_chunks):
                                self._chunks = loaded_chunks
                                self._vectors = loaded_vectors
                                self._corpus_hash = corpus_hash
                                self._rebuild_bm25()
                                return
                except Exception:
                    pass

            self._build_and_persist(chunks, corpus_hash)

    def _rebuild_bm25(self) -> None:
        if not self._chunks:
            self._bm25 = None
            return
        tokenized = [_tokenize(c.text) for c in self._chunks]
        self._bm25 = BM25Okapi(tokenized)

    def _build_and_persist(self, chunks: list[DocumentChunk], corpus_hash: str) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._chunks = chunks
        self._corpus_hash = corpus_hash
        self._rebuild_bm25()

        if not chunks:
            empty_vecs = np.zeros((0, 384), dtype=np.float32)
            self._vectors = empty_vecs
            np.save(str(self.vectors_file), empty_vecs)
            if FAISS_AVAILABLE:
                self._index = faiss.IndexFlatIP(384)
                faiss.write_index(self._index, str(self.index_file))
            self.meta_file.write_text(
                json.dumps(
                    {
                        "corpus_hash": corpus_hash,
                        "embedding_model": self.embedding_model_name,
                        "chunks": [],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            return

        embeddings = self._embed_texts([c.text for c in chunks])
        self._vectors = embeddings
        np.save(str(self.vectors_file), embeddings)

        if FAISS_AVAILABLE:
            dim = embeddings.shape[1]
            index = faiss.IndexFlatIP(dim)
            index.add(embeddings)
            self._index = index
            faiss.write_index(index, str(self.index_file))

        self.meta_file.write_text(
            json.dumps(
                {
                    "corpus_hash": corpus_hash,
                    "embedding_model": self.embedding_model_name,
                    "chunks": [c.to_dict() for c in chunks],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def search(self, query: str, top_k: int = 4) -> list[RetrievedChunk]:
        """Run hybrid dense (FAISS/NumPy) + sparse (BM25) retrieval and return top_k chunks."""
        self.ensure_loaded()
        with self._lock:
            if not self._chunks or not self._has_loaded_vectors():
                return []

            n_chunks = len(self._chunks)
            k = min(max(1, top_k), n_chunks)

            # 1. Dense semantic search via FAISS (or exact NumPy inner product fallback)
            q_vec = self._embed_texts([query])
            dense_by_idx: dict[int, float] = {}
            if FAISS_AVAILABLE and self._index is not None:
                if self._index.ntotal == 0:
                    return []
                dense_scores_raw, dense_indices = self._index.search(q_vec, n_chunks)
                for idx, score in zip(dense_indices[0], dense_scores_raw[0]):
                    if idx >= 0:
                        dense_by_idx[int(idx)] = float(max(0.0, score))
            elif self._vectors is not None and self._vectors.shape[0] > 0:
                sims = (self._vectors @ q_vec[0]).astype(np.float32)
                for idx, score in enumerate(sims):
                    dense_by_idx[idx] = float(max(0.0, score))
            else:
                return []

            # 2. Sparse lexical search via BM25 (saturating normalization avoids amplifying noise)
            bm25_raw = np.zeros(n_chunks, dtype=np.float32)
            if self._bm25 is not None:
                tokens = _tokenize(query)
                if tokens:
                    bm25_raw = np.maximum(0.0, np.array(self._bm25.get_scores(tokens), dtype=np.float32))

            bm25_norm = bm25_raw / (bm25_raw + 2.5) if np.any(bm25_raw > 0) else bm25_raw

            # 3. Hybrid score fusion: semantic vector similarity + lexical exact-token boost
            results: list[RetrievedChunk] = []
            for idx, chunk in enumerate(self._chunks):
                d_score = dense_by_idx.get(idx, 0.0)
                b_score = float(bm25_norm[idx])
                hybrid = (0.72 * d_score) + (0.28 * b_score)
                results.append(
                    RetrievedChunk(
                        chunk=chunk,
                        score=hybrid,
                        dense_score=d_score,
                        bm25_score=b_score,
                    )
                )

            results.sort(key=lambda item: item.score, reverse=True)
            return results[:k]

    def stats(self) -> dict:
        """Return index statistics without modifying state."""
        self.ensure_loaded()
        with self._lock:
            sources: dict[str, int] = {}
            for c in self._chunks:
                sources[c.source] = sources.get(c.source, 0) + 1
            backend = (
                "FAISS (IndexFlatIP) + BM25Okapi"
                if FAISS_AVAILABLE
                else "NumPy Cosine (IndexFlatIP-equiv) + BM25Okapi"
            )
            return {
                "document_count": len(sources),
                "chunk_count": len(self._chunks),
                "embedding_model": self.embedding_model_name,
                "vector_backend": backend,
                "documents": [
                    {"name": name, "chunks": count} for name, count in sorted(sources.items())
                ],
            }
