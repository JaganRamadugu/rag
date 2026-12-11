# Vespera Cloud RAG Assistant

A deployed Retrieval-Augmented Generation (RAG) web app built with **FastAPI**, **FAISS**, **FastEmbed (`BAAI/bge-small-en-v1.5`)**, **BM25 hybrid retrieval**, and an **OpenAI-compatible LLM endpoint** (configured for Groq by default).

## Architecture Overview

- **AI-1 (LLM API Integration)**: `app/rag/llm.py` integrates with Groq / any OpenAI-compatible Chat Completions API via the `openai` SDK, reading credentials exclusively from environment variables (`LLM_API_KEY` / `GROQ_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`).
- **AI-2 (Prompt Engineering)**: `app/rag/prompts.py` enforces strict context-only grounding, inline source citations (`[Source: <file> § <section>]`), prompt-injection isolation (`<retrieved_context>` tags), few-shot exemplars, and graceful `"I don't have enough information..."` refusals.
- **AI-3 (RAG Pipeline)**:
  - `docs/` contains 5 original technical handbooks for **Vespera Cloud & KestrelMesh v4.2** (proprietary ports, error codes, CLI commands, SLAs, and billing specs).
  - `app/rag/chunker.py` performs Markdown heading-aware chunking with breadcrumb metadata.
  - `app/rag/vector_store.py` indexes chunks in **FAISS (`IndexFlatIP`)** + **BM25Okapi** for hybrid dense + lexical retrieval.
- **AI-4 (Web App & UX)**: `app/main.py` + `static/` provides a responsive chat UI with loading states, error banners with retry, live document previews, runtime `.md`/`.txt` upload + re-indexing, and an expandable **Retrieved Chunks** inspector under every answer.

## Local Setup

1. Create and activate a virtual environment, then install dependencies:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```
2. Configure environment variables:
   ```bash
   cp .env.example .env
   # Edit .env and set LLM_API_KEY (e.g. your Groq API key)
   ```
3. Build the FAISS index (optional—also runs automatically on startup):
   ```bash
   python scripts/build_index.py
   ```
4. Start the server:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```
   Open <http://localhost:8000>.

## Adding Your Own Documents

Drop any `.md` or `.txt` files into `docs/` (or click **+ Add Doc** in the UI sidebar). The vector store automatically hashes `docs/` and rebuilds the FAISS + BM25 index when files change.

## Deploying to Render or Railway

### Option A: Render (using `render.yaml`)
1. Push this repo to GitHub (`.env` is excluded by `.gitignore`).
2. In Render, choose **New + → Blueprint** (or **Web Service**) and connect your repository.
3. Render detects `render.yaml` automatically (`pip install -r requirements.txt && python scripts/build_index.py`).
4. Add `LLM_API_KEY` in Render's **Environment** tab and deploy.

### Option B: Railway
1. Push this repo to GitHub and create a new Railway project from the repo.
2. Railway uses `Dockerfile` (or `Procfile`), builds the FAISS index during image build, and starts `uvicorn`.
3. Set `LLM_API_KEY`, `LLM_BASE_URL` (`https://api.groq.com/openai/v1`), and `LLM_MODEL` (`openai/gpt-oss-120b`) in Railway Variables.

## Verification Questions (Proving Real Retrieval)

Ask these questions in the deployed UI—none can be answered from general LLM pretraining without retrieving `docs/`:
1. *"Which port and protocol does KestrelMesh v4.2 use between control planes?"* → `KestrelWire/2.1` over **UDP port 44921** (`01-platform-overview.md`)
2. *"What causes `ERR_KM_4209` and how do I fix it?"* → Mesh Quorum Drift Lockout, `< 3 of 5` Raft nodes, run `vsp mesh quorum-check --verbose` (`02-api-and-error-codes.md`)
3. *"What is the drain timeout for `vsp failover promote`?"* → **45 seconds** (`--drain-timeout 45s`) (`03-cli-and-deployment-runbook.md`)
4. *"How many days are cold audit archives retained?"* → **410 days** (`04-security-and-incident-policy.md`)
5. *"Who won the 2022 FIFA World Cup?"* → Gracefully refuses with `"I don't have enough information in the Vespera knowledge base to answer that."`
