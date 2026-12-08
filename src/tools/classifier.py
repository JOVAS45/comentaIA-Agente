"""Herramientas de clasificación conectadas al modelo real del primer parcial."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from src.config import LABELS, load_params

LETTER_RE = re.compile(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]")
MAX_BATCH_COMMENTS = 200


class ClassifierUnavailableError(RuntimeError):
    """El servicio de predicción no está disponible o el modelo no está cargado."""


def validate_comment_text(value: str) -> str:
    """Valida un comentario contra las mismas reglas del backend original."""
    max_chars = load_params()["data"]["max_chars"]
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError("El comentario está vacío.")
    if len(cleaned) > max_chars:
        raise ValueError(f"Supera el máximo de {max_chars} caracteres.")
    if not LETTER_RE.search(cleaned):
        raise ValueError("El comentario no contiene palabras.")
    return cleaned


def _require_loaded_service(service: Any) -> None:
    if service is None or not getattr(service, "loaded", False):
        raise ClassifierUnavailableError(
            "El servicio de predicción del primer parcial no está disponible "
            "(modelo no cargado o desconectado)."
        )


def classify_comment(service: Any, text: str) -> dict:
    """Ejecuta el clasificador real sobre un único comentario."""
    _require_loaded_service(service)
    clean = validate_comment_text(text)
    try:
        prediction = service.predict([clean])[0]
    except Exception as exc:  # noqa: BLE001
        raise ClassifierUnavailableError(f"Error al ejecutar el clasificador: {exc}") from exc
    return {
        "texto": clean,
        "clase": prediction["clase"],
        "probabilidad": prediction["probabilidad"],
        "probabilidades": prediction["probabilidades"],
    }


def analyze_batch(service: Any, comments: list[str]) -> dict:
    """Clasifica un lote de comentarios usando exclusivamente el modelo real."""
    _require_loaded_service(service)
    if not comments:
        raise ValueError("No se recibieron comentarios para analizar.")
    if len(comments) > MAX_BATCH_COMMENTS:
        raise ValueError(
            f"Se recibieron {len(comments)} comentarios; el límite por análisis es {MAX_BATCH_COMMENTS}."
        )

    valid_texts: list[str] = []
    skipped: list[dict] = []
    for idx, raw in enumerate(comments, start=1):
        try:
            valid_texts.append(validate_comment_text(raw))
        except ValueError as exc:
            skipped.append({"fila": idx, "texto": str(raw)[:80], "motivo": str(exc)})

    if not valid_texts:
        raise ValueError("Ninguno de los comentarios ingresados contiene texto válido.")

    try:
        predictions = service.predict(valid_texts)
    except Exception as exc:  # noqa: BLE001
        raise ClassifierUnavailableError(f"Fallo del servicio de predicción: {exc}") from exc

    items = [
        {
            "texto": text,
            "clase": pred["clase"],
            "probabilidad": pred["probabilidad"],
            "probabilidades": pred["probabilidades"],
        }
        for text, pred in zip(valid_texts, predictions)
    ]
    counts = Counter(item["clase"] for item in items)
    distribution = {label: counts.get(label, 0) for label in LABELS}
    bundle = getattr(service, "bundle", None) or {}
    return {
        "total": len(items),
        "distribution": distribution,
        "items": items,
        "skipped": skipped,
        "model": {
            "nombre": bundle.get("label", "Modelo ML"),
            "version": bundle.get("version", "desconocida"),
        },
    }

