"""Pre-build the FAISS index and cache the local embedding model before server boot."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.rag.vector_store import HybridVectorStore


def main() -> None:
    settings = get_settings()
    store = HybridVectorStore(
        docs_dir=settings.docs_dir,
        storage_dir=settings.storage_dir,
        embedding_model=settings.embedding_model,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    store.ensure_loaded(force_rebuild=True)
    stats = store.stats()
    print(
        f"Indexed {stats['document_count']} documents into {stats['chunk_count']} chunks "
        f"using {stats['embedding_model']} -> {settings.storage_dir}"
    )


if __name__ == "__main__":
    main()
