"""Especialista Opportunity Analyst: prioriza señales reales de compra."""

from __future__ import annotations

from src.tools.opportunity_score import calculate_opportunity_score


class OpportunityAnalyst:
    """Evalúa y ordena comentarios con potencial comercial."""

    def analyze(self, classified_items: list[dict], top_k: int = 15) -> dict:
        opportunities = calculate_opportunity_score(classified_items)
        high_priority = [o for o in opportunities if o["score"] >= 70.0]
        return {
            "opportunities": opportunities[:top_k],
            "total_detected": len(opportunities),
            "high_priority_count": len(high_priority),
        }

