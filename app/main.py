"""FastAPI web server and RAG API endpoints (AI-4)."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import BASE_DIR, Settings, get_settings
from app.rag.llm import LLMClient, LLMConfigError, LLMUpstreamError
from app.rag.prompts import build_rag_messages
from app.rag.vector_store import HybridVectorStore, RetrievedChunk

STATIC_DIR = BASE_DIR / "static"
SAFE_FILENAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,80}\.(md|txt)$")
MAX_UPLOAD_BYTES = 512 * 1024  # 512 KB per uploaded document


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list)
    top_k: int | None = Field(default=None, ge=1, le=8)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = custom_settings or get_settings()
    vector_store = HybridVectorStore(
        docs_dir=settings.docs_dir,
        storage_dir=settings.storage_dir,
        embedding_model=settings.embedding_model,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    llm_client = LLMClient(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        vector_store.ensure_loaded()
        yield

    app = FastAPI(
        title="Vespera Cloud RAG Assistant",
        description="Retrieval-Augmented Generation assistant grounded in Vespera Cloud & KestrelMesh v4.2 documentation.",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    app.state.settings = settings
    app.state.vector_store = vector_store
    app.state.llm_client = llm_client

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="Frontend index.html not found.")
        return FileResponse(index_path)

    @app.get("/api/health")
    async def health() -> dict:
        stats = vector_store.stats()
        return {
            "status": "ok",
            "llm_configured": llm_client.is_configured(),
            "llm_model": settings.llm_model,
            "llm_base_url": settings.llm_base_url,
            "index": stats,
        }

    @app.get("/api/docs")
    async def list_documents() -> dict:
        stats = vector_store.stats()
        docs_info = []
        for doc in stats["documents"]:
            file_path = settings.docs_dir / doc["name"]
            size_bytes = file_path.stat().st_size if file_path.exists() else 0
            docs_info.append(
                {
                    "name": doc["name"],
                    "chunks": doc["chunks"],
                    "size_bytes": size_bytes,
                }
            )
        return {
            "document_count": stats["document_count"],
            "chunk_count": stats["chunk_count"],
            "documents": docs_info,
        }

    @app.get("/api/docs/{filename}")
    async def get_document(filename: str) -> dict:
        if not SAFE_FILENAME_RE.match(filename):
            raise HTTPException(status_code=400, detail="Invalid document filename.")
        target = (settings.docs_dir / filename).resolve()
        if target.parent != settings.docs_dir.resolve() or not target.is_file():
            raise HTTPException(status_code=404, detail="Document not found.")
        return {
            "name": target.name,
            "content": target.read_text(encoding="utf-8", errors="replace"),
        }

    @app.post("/api/docs/upload")
    async def upload_document(file: UploadFile = File(...)) -> dict:
        raw_name = Path(file.filename or "").name
        sanitized = re.sub(r"[^a-zA-Z0-9._-]", "-", raw_name)
        if not SAFE_FILENAME_RE.match(sanitized):
            raise HTTPException(
                status_code=400,
                detail="Only .md and .txt filenames (alphanumeric, '.', '_', '-') are allowed.",
            )

        payload = await file.read()
        if not payload:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if len(payload) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=400,
                detail="File exceeds 512 KB upload limit.",
            )

        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=400, detail="File must be valid UTF-8 text or Markdown."
            ) from exc

        settings.docs_dir.mkdir(parents=True, exist_ok=True)
        dest = (settings.docs_dir / sanitized).resolve()
        if dest.parent != settings.docs_dir.resolve():
            raise HTTPException(status_code=400, detail="Invalid target path.")

        dest.write_text(text, encoding="utf-8")
        vector_store.ensure_loaded(force_rebuild=True)
        stats = vector_store.stats()

        return {
            "message": f"Indexed '{sanitized}' successfully.",
            "filename": sanitized,
            "index": stats,
        }

    @app.post("/api/chat")
    async def chat(request: ChatRequest) -> JSONResponse:
        query = request.message.strip()
        if not query:
            raise HTTPException(status_code=400, detail="Message cannot be empty.")

        top_k = request.top_k or settings.top_k
        retrieved: list[RetrievedChunk] = vector_store.search(query, top_k=top_k)

        max_dense = max((item.dense_score for item in retrieved), default=0.0)
        max_bm25 = max((item.bm25_score for item in retrieved), default=0.0)
        has_strong_match = (max_dense >= settings.min_dense_score) or (max_bm25 > 0.25)

        messages = build_rag_messages(
            user_query=query,
            retrieved_chunks=retrieved,
            history=[turn.model_dump() for turn in request.history],
        )

        try:
            result = llm_client.generate(messages)
        except LLMConfigError as exc:
            return JSONResponse(status_code=503, content={"detail": str(exc), "code": "LLM_NOT_CONFIGURED"})
        except LLMUpstreamError as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": str(exc), "code": "LLM_UPSTREAM_ERROR"},
            )

        unique_citations = []
        seen_keys: set[tuple[str, str]] = set()
        for item in retrieved:
            key = (item.chunk.source, item.chunk.section)
            if key not in seen_keys:
                seen_keys.add(key)
                unique_citations.append(
                    {
                        "source": item.chunk.source,
                        "section": item.chunk.section,
                        "score": round(item.score, 4),
                    }
                )

        refused = "don't have enough information" in result.answer.lower()

        return JSONResponse(
            status_code=200,
            content={
                "answer": result.answer,
                "grounded": has_strong_match and not refused,
                "refused": refused,
                "model": result.model,
                "latency_ms": result.latency_ms,
                "usage": {
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "total_tokens": result.total_tokens,
                },
                "citations": unique_citations,
                "retrieved_chunks": [item.to_dict() for item in retrieved],
            },
        )

    return app


app = create_app()
