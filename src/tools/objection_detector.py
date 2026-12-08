"""Detección y categorización de objeciones comerciales."""

from __future__ import annotations

from collections import defaultdict

OBJECTION_CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ("Precio percibido alto", ("caro", "costoso", "mucho", "rebaja", "descuento", "no alcanza")),
    ("Costo o cobertura de envío", ("envio", "envío", "delivery", "lejos", "tarda", "demora")),
    ("Desconfianza / originalidad / garantía", ("original", "estafa", "llega", "confi", "garantia", "garantía", "falso")),
    ("Falta de talla o stock", ("no hay", "agotado", "sin talla", "no queda")),
]


def detect_objections(classified_items: list[dict]) -> list[dict]:
    """Identifica objeciones reales y motivos de resistencia a la compra."""
    grouped: dict[str, list[str]] = defaultdict(list)

    for item in classified_items:
        lower = item["texto"].lower()
        matched = False
        if item["clase"] == "Objecion" or any(
            kw in lower for _, kws in OBJECTION_CATEGORIES for kw in kws if kw in ("caro", "estafa", "original", "garantia", "garantía")
        ):
            for category, keywords in OBJECTION_CATEGORIES:
                if any(kw in lower for kw in keywords):
                    grouped[category].append(item["texto"])
                    matched = True
                    break
            if not matched and item["clase"] == "Objecion":
                grouped["Objeción general"].append(item["texto"])

    return [
        {
            "category": category,
            "count": len(examples),
            "examples": examples[:5],
        }
        for category, examples in sorted(grouped.items(), key=lambda kv: -len(kv[1]))
    ]

