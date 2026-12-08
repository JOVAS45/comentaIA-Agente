"""Construcción del informe estructurado final del agente."""

from __future__ import annotations


def generate_report(
    *,
    analysis_id: str,
    status: str,
    request_message: str,
    route: str,
    summary: str,
    classification: dict | None,
    opportunities: list[dict],
    insights: list[dict],
    objections: list[dict],
    recommendations: list[dict],
    suggested_posts: list[str],
    execution: dict,
    sources: list[dict] | None = None,
) -> dict:
    """Ensambla la respuesta estructurada completa del análisis agéntico."""
    return {
        "status": status,
        "analysis_id": analysis_id,
        "request_message": request_message,
        "route": route,
        "summary": summary,
        "comments_count": classification["total"] if classification else 0,
        "classification": classification,
        "opportunities": opportunities,
        "customer_insights": insights,
        "objections": objections,
        "recommendations": recommendations,
        "suggested_posts": suggested_posts,
        "execution": execution,
        "sources": sources or [],
    }

