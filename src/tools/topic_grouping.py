"""Agrupación de comentarios por temas comerciales y preguntas frecuentes."""

from __future__ import annotations

from collections import defaultdict

TOPIC_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Precios y descuentos", ("precio", "cuanto", "cuánto", "cuesta", "sale", "vale", "caro", "barato", "rebaja", "bs")),
    ("Tallas, stock y variantes", ("talla", "color", "negro", "blanco", "rojo", "queda", "stock", "disponible", "hay en")),
    ("Pago y QR", ("qr", "pago", "pagar", "transfer", "efectivo", "tarjeta", "yape", "tigo")),
    ("Envíos y entregas", ("envio", "envío", "envian", "envían", "delivery", "entrega", "llega", "tienda", "ubicacion", "donde")),
    ("Garantía y originalidad", ("garantia", "garantía", "original", "calidad", "estafa", "confiable", "seguro", "cambia")),
    ("Cierre directo de pedido", ("quiero", "qro", "mio", "mío", "llevo", "separ", "aparta", "compro", "reser")),
]


def _detect_topic(item: dict) -> str:
    lower = item["texto"].lower()
    for topic, keywords in TOPIC_RULES:
        if any(kw in lower for kw in keywords):
            return topic
    if item["clase"] == "Pedido":
        return "Cierre directo de pedido"
    if item["clase"] == "PagoEnvio":
        return "Envíos y entregas"
    if item["clase"] == "Pregunta":
        return "Consultas generales de producto"
    if item["clase"] == "Objecion":
        return "Fricción y objeciones"
    return "Interacción social / Otros"


def group_comment_topics(classified_items: list[dict]) -> dict:
    """Agrupa comentarios por tema, identifica preguntas frecuentes y señales."""
    groups: dict[str, list[dict]] = defaultdict(list)
    faqs: list[str] = []

    for item in classified_items:
        topic = _detect_topic(item)
        groups[topic].append(item)
        if item["clase"] in ("Pregunta", "PagoEnvio") and len(faqs) < 8:
            faqs.append(item["texto"])

    topics_summary = [
        {
            "topic": topic,
            "count": len(items),
            "dominant_class": max(
                {i["clase"] for i in items},
                key=lambda c: sum(1 for i in items if i["clase"] == c),
            ),
            "examples": [i["texto"] for i in items[:3]],
        }
        for topic, items in sorted(groups.items(), key=lambda kv: -len(kv[1]))
    ]

    market_signals: list[dict] = []
    for entry in topics_summary:
        if entry["topic"] in ("Envíos y entregas", "Pago y QR", "Garantía y originalidad") and entry["count"] >= 1:
            market_signals.append({
                "signal": f"Demanda informativa en {entry['topic']}",
                "count": entry["count"],
                "examples": entry["examples"],
            })

    return {
        "topics": topics_summary,
        "frequent_questions": faqs,
        "market_signals": market_signals,
    }

