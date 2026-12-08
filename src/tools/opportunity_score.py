"""Cálculo heurístico de prioridad comercial: S = 0.50*I + 0.30*U + 0.20*C."""

from __future__ import annotations

import re

# Base de intensidad comercial (I) según la clase real asignada por el modelo.
BASE_INTENT_BY_CLASS = {
    "Pedido": 86.0,
    "PagoEnvio": 68.0,
    "Pregunta": 52.0,
    "Objecion": 34.0,
    "Otros": 8.0,
}

BUYING_SIGNALS = (
    "quiero", "qro", "mio", "mío", "mia", "mía", "llevo", "separ", "aparta",
    "compro", "reser", "dame", "yo ", "talla", "color", "precio", "cuanto",
    "cuánto", "cuesta", "sale", "qr", "transfer", "envio", "envío", "delivery",
)

URGENCY_SIGNALS = (
    "ya", "ahora", "hoy", "urgente", "rapido", "rápido", "ultimo", "último",
    "ultima", "última", "solo queda", "porfa", "xfa", "plis", "yo!", "mio", "mío",
)

ELONGATED_OR_BANG_RE = re.compile(r"!+|(\w)\1{2,}")


def _clamp(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 1)


def _intent_score(item: dict) -> float:
    base = BASE_INTENT_BY_CLASS.get(item["clase"], 10.0)
    probs = item.get("probabilidades", {})
    # Suma ponderada con las probabilidades de clases accionables.
    actionable_bonus = (
        probs.get("Pedido", 0.0) * 12.0
        + probs.get("PagoEnvio", 0.0) * 6.0
        + probs.get("Pregunta", 0.0) * 4.0
    )
    lower = item["texto"].lower()
    hits = sum(1 for kw in BUYING_SIGNALS if kw in lower)
    return _clamp(base + actionable_bonus + min(hits * 4.0, 12.0))


def _urgency_score(item: dict) -> float:
    lower = item["texto"].lower()
    hits = sum(1 for kw in URGENCY_SIGNALS if kw in lower)
    base = 55.0 if item["clase"] == "Pedido" else 35.0 if item["clase"] in ("PagoEnvio", "Pregunta") else 15.0
    punctuation_bonus = 10.0 if ELONGATED_OR_BANG_RE.search(lower) else 0.0
    return _clamp(base + min(hits * 12.0, 35.0) + punctuation_bonus)


def _explain(item: dict, intent: float, urgency: float, confidence: float) -> str:
    clase = item["clase"]
    if clase == "Pedido":
        return (
            f"Señal directa de compra (clase Pedido, confianza {confidence:.0f}%). "
            f"Atender primero para cerrar la venta (I={intent:.0f}, U={urgency:.0f})."
        )
    if clase == "PagoEnvio":
        return (
            f"Consulta operativa previa al cierre (PagoEnvio, confianza {confidence:.0f}%). "
            f"Responder medio de pago o envío destraba la compra."
        )
    if clase == "Pregunta":
        return (
            f"Interés activo en el producto (Pregunta, confianza {confidence:.0f}%). "
            f"Aclarar precio, talla o disponibilidad."
        )
    if clase == "Objecion":
        return (
            f"Posible freno comercial (Objeción, confianza {confidence:.0f}%). "
            f"Requiere respuesta de respaldo o garantía."
        )
    return f"Comentario de baja prioridad comercial (Otros, confianza {confidence:.0f}%)."


def calculate_opportunity_score(classified_items: list[dict], min_score: float = 25.0) -> list[dict]:
    """Calcula S = 0.50*I + 0.30*U + 0.20*C y devuelve oportunidades ordenadas."""
    scored: list[dict] = []
    for item in classified_items:
        intent = _intent_score(item)
        urgency = _urgency_score(item)
        confidence = _clamp(float(item["probabilidad"]) * 100.0)
        score = round(0.50 * intent + 0.30 * urgency + 0.20 * confidence, 1)
        if score < min_score and item["clase"] == "Otros":
            continue
        scored.append({
            "texto": item["texto"],
            "clase": item["clase"],
            "probabilidad": item["probabilidad"],
            "score": score,
            "intent_score": intent,
            "urgency_score": urgency,
            "confidence_score": confidence,
            "reason": _explain(item, intent, urgency, confidence),
        })
    scored.sort(key=lambda row: (-row["score"], -row["probabilidad"]))
    return scored

