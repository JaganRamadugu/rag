"""Markdown-aware document chunker for the Vespera knowledge base."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
SUPPORTED_EXTENSIONS = {".md", ".txt"}


@dataclass(frozen=True)
class DocumentChunk:
    """A single indexed text chunk with source and section provenance."""

    chunk_id: str
    source: str
    section: str
    text: str
    char_count: int

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> DocumentChunk:
        return cls(**data)


def _split_large_block(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split a block of text into overlapping windows along paragraph/line breaks."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        candidate = f"{current}\n\n{para}".strip() if current else para
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)
            tail = current[-overlap:].strip() if overlap > 0 else ""
            current = f"{tail}\n\n{para}".strip() if tail else para
        else:
            current = para

        while len(current) > max_chars:
            split_at = current.rfind(" ", 0, max_chars)
            if split_at < max_chars // 2:
                split_at = max_chars
            chunks.append(current[:split_at].strip())
            tail = current[max(0, split_at - overlap) : split_at].strip() if overlap > 0 else ""
            rest = current[split_at:].strip()
            current = f"{tail} {rest}".strip() if tail else rest

    if current:
        chunks.append(current)

    return chunks


def _extract_sections(markdown_text: str, fallback_section: str) -> list[tuple[str, str]]:
    """Split markdown text into (section_breadcrumb, body) pairs."""
    lines = markdown_text.splitlines()
    stack: list[tuple[int, str]] = []
    sections: list[tuple[str, str]] = []
    buffer: list[str] = []

    def current_breadcrumb() -> str:
        if not stack:
            return fallback_section
        return " > ".join(title for _, title in stack)

    for line in lines:
        match = HEADING_RE.match(line)
        if match:
            body = "\n".join(buffer).strip()
            if body:
                sections.append((current_breadcrumb(), body))
            buffer.clear()

            level = len(match.group(1))
            title = match.group(2).replace("`", "").strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            buffer.append(line)

    tail_body = "\n".join(buffer).strip()
    if tail_body:
        sections.append((current_breadcrumb(), tail_body))

    if not sections and markdown_text.strip():
        sections.append((fallback_section, markdown_text.strip()))

    return sections


def chunk_document(
    path: Path,
    chunk_size: int = 650,
    chunk_overlap: int = 100,
) -> list[DocumentChunk]:
    """Chunk a single .md or .txt file into self-contained DocumentChunk instances."""
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return []

    source = path.name
    sections = _extract_sections(raw, fallback_section=path.stem)
    result: list[DocumentChunk] = []
    seq = 0

    for section_title, body in sections:
        pieces = _split_large_block(body, max_chars=chunk_size, overlap=chunk_overlap)
        for piece in pieces:
            seq += 1
            contextualized = f"[{source} | {section_title}]\n{piece}"
            digest = hashlib.sha1(f"{source}:{seq}:{contextualized}".encode("utf-8")).hexdigest()[:8]
            chunk_id = f"{path.stem}#{seq:02d}-{digest}"
            result.append(
                DocumentChunk(
                    chunk_id=chunk_id,
                    source=source,
                    section=section_title,
                    text=contextualized,
                    char_count=len(contextualized),
                )
            )

    return result


def load_and_chunk_directory(
    docs_dir: Path,
    chunk_size: int = 650,
    chunk_overlap: int = 100,
) -> tuple[list[DocumentChunk], str]:
    """Load all supported documents in docs_dir and compute a deterministic corpus hash."""
    if not docs_dir.exists():
        docs_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(
        p for p in docs_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    hasher = hashlib.sha256()
    all_chunks: list[DocumentChunk] = []

    for file_path in files:
        content = file_path.read_bytes()
        hasher.update(file_path.name.encode("utf-8"))
        hasher.update(content)
        all_chunks.extend(
            chunk_document(file_path, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        )

    hasher.update(f"{chunk_size}:{chunk_overlap}".encode("utf-8"))
    return all_chunks, hasher.hexdigest()
