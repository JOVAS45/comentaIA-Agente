"""Recupera fragmentos relevantes de la documentación local del proyecto."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer

CHUNK_CHARS = 1000
TOP_K = 4
MIN_SCORE = 0.04


class ProjectKnowledgeError(RuntimeError):
    """La documentación necesaria para responder no está disponible."""


def _chunk_section(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        pieces = (
            [paragraph[index:index + CHUNK_CHARS] for index in range(0, len(paragraph), CHUNK_CHARS)]
            if len(paragraph) > CHUNK_CHARS
            else [paragraph]
        )
        for piece in pieces:
            if current and len(current) + len(piece) + 2 > CHUNK_CHARS:
                chunks.append(current)
                current = ""
            current = f"{current}\n\n{piece}".strip()
    if current:
        chunks.append(current)
    return chunks


def _read_chunks(root: Path) -> list[dict[str, str]]:
    files = [root / "README.md", root / "data" / "README.md"]
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        files.extend(sorted(docs_dir.glob("*.md")))

    chunks: list[dict[str, str]] = []
    for path in files:
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise ProjectKnowledgeError(f"No se pudo leer la fuente {path.name}: {exc}") from exc

        section = "Documento"
        section_lines: list[str] = []

        def append_section() -> None:
            for chunk in _chunk_section("\n".join(section_lines)):
                chunks.append({
                    "file": path.relative_to(root).as_posix(),
                    "section": section,
                    "excerpt": chunk,
                })

        for line in content.splitlines():
            if line.startswith("#"):
                append_section()
                section = line.lstrip("#").strip() or "Documento"
                section_lines = []
            else:
                section_lines.append(line)
        append_section()

    if not chunks:
        raise ProjectKnowledgeError("No se encontraron documentos Markdown para consultar.")
    return chunks


@lru_cache(maxsize=1)
def _load_index() -> tuple[list[dict[str, str]], TfidfVectorizer, object]:
    root = Path(__file__).resolve().parents[2]
    chunks = _read_chunks(root)
    vectorizer = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        ngram_range=(1, 2),
        sublinear_tf=True,
        token_pattern=r"(?u)\b\w\w+\b",
    )
    matrix = vectorizer.fit_transform([
        f"{chunk['section']} {chunk['excerpt']}"
        for chunk in chunks
    ])
    return chunks, vectorizer, matrix


def retrieve_project_docs(query: str, *, top_k: int = TOP_K) -> list[dict]:
    """Devuelve los fragmentos mejor puntuados con fuente y encabezado."""
    clean_query = (query or "").strip()
    if not clean_query:
        raise ValueError("La consulta documental no puede estar vacía.")
    if top_k < 1:
        raise ValueError("top_k debe ser mayor que cero.")

    chunks, vectorizer, matrix = _load_index()
    query_vector = vectorizer.transform([clean_query])
    scores = (matrix @ query_vector.T).toarray().ravel()
    ordered = scores.argsort()[::-1]

    results = []
    for index in ordered:
        score = float(scores[index])
        if score < MIN_SCORE:
            break
        chunk = chunks[int(index)]
        results.append({
            **chunk,
            "score": round(score, 4),
        })
        if len(results) >= top_k:
            break
    return results
