"""Especialista Customer Insights Analyst: agrupa temas, preguntas y objeciones."""

from __future__ import annotations

from src.tools.objection_detector import detect_objections
from src.tools.topic_grouping import group_comment_topics


class CustomerInsightsAnalyst:
    """Extrae patrones de comportamiento, dudas frecuentes y objeciones."""

    def analyze(self, classified_items: list[dict]) -> dict:
        topic_data = group_comment_topics(classified_items)
        objections = detect_objections(classified_items)

        insights: list[dict] = []
        for topic in topic_data["topics"]:
            insights.append({
                "kind": "topic",
                "topic": topic["topic"],
                "detail": f"{topic['count']} comentario(s) (clase dominante: {topic['dominant_class']}). "
                          f"Ejemplos: {', '.join(topic['examples'])}",
                "count": topic["count"],
            })
        for sig in topic_data["market_signals"]:
            insights.append({
                "kind": "market_signal",
                "topic": sig["signal"],
                "detail": f"Señal recurrente en {sig['count']} comentario(s): {', '.join(sig['examples'])}",
                "count": sig["count"],
            })

        return {
            "insights": insights,
            "frequent_questions": topic_data["frequent_questions"],
            "objections": objections,
        }

