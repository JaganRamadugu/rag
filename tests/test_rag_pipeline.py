"""Tests for chunking, FAISS+BM25 retrieval, prompt engineering, and FastAPI endpoints."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR, Settings
from app.main import create_app
from app.rag.chunker import load_and_chunk_directory
from app.rag.llm import LLMResult
from app.rag.prompts import SYSTEM_PROMPT, build_rag_messages
from app.rag.vector_store import HybridVectorStore


@pytest.fixture(scope="module")
def built_store(tmp_path_factory) -> HybridVectorStore:
    storage_dir = tmp_path_factory.mktemp("storage")
    store = HybridVectorStore(
        docs_dir=BASE_DIR / "docs",
        storage_dir=storage_dir,
        embedding_model="BAAI/bge-small-en-v1.5",
        chunk_size=650,
        chunk_overlap=100,
        model_cache_dir=BASE_DIR / "storage" / "model_cache",
    )
    store.ensure_loaded(force_rebuild=True)
    return store


def test_chunker_loads_all_knowledge_base_docs():
    chunks, corpus_hash = load_and_chunk_directory(BASE_DIR / "docs")
    assert len(chunks) >= 15
    assert len(corpus_hash) == 64
    sources = {c.source for c in chunks}
    assert sources == {
        "01-platform-overview.md",
        "02-api-and-error-codes.md",
        "03-cli-and-deployment-runbook.md",
        "04-security-and-incident-policy.md",
        "05-pricing-and-billing-faq.md",
    }


@pytest.mark.parametrize(
    ("query", "expected_source", "expected_snippet"),
    [
        (
            "Which port and protocol does KestrelMesh v4.2 use between control planes?",
            "01-platform-overview.md",
            "44921",
        ),
        (
            "What causes ERR_KM_4209 and how do I fix it?",
            "02-api-and-error-codes.md",
            "ERR_KM_4209",
        ),
        (
            "What is the drain timeout for vsp failover promote?",
            "03-cli-and-deployment-runbook.md",
            "45s",
        ),
        (
            "How many days are cold audit archives retained?",
            "04-security-and-incident-policy.md",
            "410 days",
        ),
        (
            "What is the SLA credit when monthly availability is below 99.50%?",
            "05-pricing-and-billing-faq.md",
            "50%",
        ),
    ],
)
def test_hybrid_retrieval_finds_exact_document(
    built_store: HybridVectorStore,
    query: str,
    expected_source: str,
    expected_snippet: str,
):
    results = built_store.search(query, top_k=3)
    assert len(results) == 3
    top = results[0]
    assert top.chunk.source == expected_source
    assert expected_snippet in top.chunk.text


def test_out_of_scope_query_has_low_lexical_and_dense_relevance(built_store: HybridVectorStore):
    results = built_store.search("Who won the 2022 FIFA World Cup and what is the capital of France?", top_k=3)
    assert results
    assert results[0].bm25_score < 0.1
    assert results[0].dense_score < 0.55


def test_prompt_engineering_includes_system_fewshot_and_context(built_store: HybridVectorStore):
    chunks = built_store.search("ERR_KM_4209", top_k=2)
    messages = build_rag_messages(
        user_query="How do I resolve ERR_KM_4209?",
        retrieved_chunks=chunks,
        history=[{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}],
    )
    assert messages[0]["role"] == "system"
    assert "Context-Only Answers" in SYSTEM_PROMPT
    assert messages[-1]["role"] == "user"
    assert "<retrieved_context>" in messages[-1]["content"]
    assert "ERR_KM_4209" in messages[-1]["content"]


def test_api_endpoints_and_error_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    docs_copy = tmp_path / "docs"
    shutil.copytree(BASE_DIR / "docs", docs_copy)
    storage_dir = tmp_path / "storage"

    settings = Settings(
        llm_api_key="",  # Intentionally unset to verify 503 error handling
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="llama-3.3-70b-versatile",
        llm_temperature=0.15,
        llm_max_tokens=700,
        embedding_model="BAAI/bge-small-en-v1.5",
        docs_dir=docs_copy,
        storage_dir=storage_dir,
        chunk_size=650,
        chunk_overlap=100,
        top_k=4,
        min_dense_score=0.38,
    )
    app = create_app(custom_settings=settings)
    app.state.vector_store.model_cache_dir = BASE_DIR / "storage" / "model_cache"

    with TestClient(app) as client:
        # 1. UI serves
        home = client.get("/")
        assert home.status_code == 200
        assert "Vespera Docs AI" in home.text

        # 2. Health & docs endpoints
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["llm_configured"] is False
        assert health["index"]["document_count"] == 5

        doc_res = client.get("/api/docs/01-platform-overview.md")
        assert doc_res.status_code == 200
        assert "44921" in doc_res.json()["content"]

        # Reject invalid filenames & path traversal
        assert client.get("/api/docs/.env").status_code == 400
        assert client.get("/api/docs/..%2F.env").status_code in {400, 404}

        # 3. Missing API key returns clean 503 JSON error
        err_chat = client.post("/api/chat", json={"message": "What port does KestrelWire use?"})
        assert err_chat.status_code == 503
        assert err_chat.json()["code"] == "LLM_NOT_CONFIGURED"

        # 4. Upload a new doc at runtime and verify it is immediately retrievable
        upload_res = client.post(
            "/api/docs/upload",
            files={
                "file": (
                    "06-custom-release-notes.md",
                    b"# Release 4.2.12 Notes\n\nThe secret codename for Build 4.2.12 is **Cobalt-Falcon-99**.\n",
                    "text/markdown",
                )
            },
        )
        assert upload_res.status_code == 200
        assert upload_res.json()["index"]["document_count"] == 6

        # 5. Mock LLM generation to verify full /api/chat response contract
        def fake_generate(_messages):
            return LLMResult(
                answer="Build 4.2.12 is codenamed **Cobalt-Falcon-99** [Source: 06-custom-release-notes.md § Release 4.2.12 Notes].",
                model="mock-llama-3.3-70b",
                latency_ms=42,
                prompt_tokens=150,
                completion_tokens=25,
                total_tokens=175,
            )

        monkeypatch.setattr(app.state.llm_client, "generate", fake_generate)
        ok_chat = client.post(
            "/api/chat",
            json={"message": "What is the codename for Build 4.2.12?"},
        )
        assert ok_chat.status_code == 200
        payload = ok_chat.json()
        assert payload["grounded"] is True
        assert payload["refused"] is False
        assert "Cobalt-Falcon-99" in payload["answer"]
        assert payload["retrieved_chunks"][0]["source"] == "06-custom-release-notes.md"
