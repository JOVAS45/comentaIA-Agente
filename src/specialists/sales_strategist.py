"""Especialista Sales Strategist: convierte hallazgos reales en acciones con Gemini."""

from __future__ import annotations

from typing import Any


class SalesStrategist:
    """Usa el LLM (Gemini) sobre hallazgos reales para redactar acciones y respuestas."""

    def __init__(self, llm_service: Any):
        self.llm_service = llm_service

    def recommend(
        self,
        *,
        message: str,
        route: str,
        distribution: dict[str, int],
        opportunities: list[dict],
        insights: list[dict],
        objections: list[dict],
    ) -> dict:
        findings = {
            "route": route,
            "distribution": distribution,
            "top_opportunities": opportunities[:6],
            "insights": insights[:6],
            "objections": objections[:5],
        }
        return self.llm_service.strategize(message=message, findings=findings)

