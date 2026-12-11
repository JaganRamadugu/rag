"""Application configuration loaded securely from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the Vespera RAG Assistant."""

    llm_api_key: str
    llm_base_url: str
    llm_model: str
    llm_temperature: float
    llm_max_tokens: int
    embedding_model: str
    docs_dir: Path
    storage_dir: Path
    chunk_size: int
    chunk_overlap: int
    top_k: int
    min_dense_score: float


def get_settings() -> Settings:
    """Read configuration from environment variables with safe defaults."""
    api_key = (
        os.getenv("LLM_API_KEY")
        or os.getenv("GROQ_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or ""
    ).strip()

    base_url = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").strip()
    model = os.getenv("LLM_MODEL", "openai/gpt-oss-120b").strip()

    docs_dir = Path(os.getenv("DOCS_DIR", str(BASE_DIR / "docs"))).resolve()
    storage_dir = Path(os.getenv("STORAGE_DIR", str(BASE_DIR / "storage"))).resolve()

    return Settings(
        llm_api_key=api_key,
        llm_base_url=base_url,
        llm_model=model,
        llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.15")),
        llm_max_tokens=int(os.getenv("LLM_MAX_TOKENS", "700")),
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5").strip(),
        docs_dir=docs_dir,
        storage_dir=storage_dir,
        chunk_size=int(os.getenv("CHUNK_SIZE", "650")),
        chunk_overlap=int(os.getenv("CHUNK_OVERLAP", "100")),
        top_k=int(os.getenv("TOP_K", "4")),
        min_dense_score=float(os.getenv("MIN_DENSE_SCORE", "0.38")),
    )
