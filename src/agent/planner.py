"""Patrón Planning: genera y valida un plan seguro antes de ejecutar herramientas."""

from __future__ import annotations

from typing import Any

from src.agent.state import ALLOWED_TOOLS, MAX_PLAN_STEPS, AgentPlan

DEFAULT_STEPS_BY_ROUTE: dict[str, list[str]] = {
    "full_analysis": [
        "analyze_batch",
        "calculate_opportunity_score",
        "group_comment_topics",
        "detect_objections",
        "generate_strategy",
        "generate_report",
    ],
    "opportunities_only": [
        "analyze_batch",
        "calculate_opportunity_score",
        "generate_strategy",
        "generate_report",
    ],
    "insights_only": [
        "analyze_batch",
        "group_comment_topics",
        "detect_objections",
        "generate_strategy",
        "generate_report",
    ],
    "project_docs": [
        "retrieve_project_docs",
        "answer_from_docs",
        "generate_report",
    ],
}


def validate_and_normalize_plan(plan: AgentPlan, *, has_comments: bool) -> AgentPlan:
    """Verifica orden, viabilidad y herramientas permitidas antes de ejecutar."""
    route = plan.route

    if route == "out_of_scope":
        return AgentPlan(
            route="out_of_scope",
            reasoning=plan.reasoning,
            steps=[],
            follow_up_question=plan.follow_up_question or (
                "Solo puedo ayudarte a analizar comentarios de ventas, detectar oportunidades "
                "comerciales, identificar objeciones y proponer acciones de respuesta."
            ),
        )

    if route == "project_docs":
        return AgentPlan(
            route="project_docs",
            reasoning=plan.reasoning,
            steps=list(DEFAULT_STEPS_BY_ROUTE["project_docs"]),
            follow_up_question=None,
        )

    if route == "needs_info" or not has_comments:
        return AgentPlan(
            route="needs_info",
            reasoning=plan.reasoning or "Faltan comentarios para poder ejecutar el análisis.",
            steps=[],
            follow_up_question=plan.follow_up_question or (
                "Necesito que me envíes al menos un comentario (pegado en texto o en un archivo CSV/TXT) "
                "para clasificarlo y generar inteligencia comercial."
            ),
        )

    filtered = [step for step in plan.steps if step in ALLOWED_TOOLS]
    # Deduplicar manteniendo el orden propuesto por el LLM.
    seen: set[str] = set()
    ordered: list[str] = []
    for step in filtered:
        if step not in seen:
            seen.add(step)
            ordered.append(step)

    if not ordered:
        ordered = list(DEFAULT_STEPS_BY_ROUTE[route])

    # Garantizar invariantes de viabilidad: primero clasificar, al final reportar.
    if "analyze_batch" not in ordered:
        ordered.insert(0, "analyze_batch")
    elif ordered[0] != "analyze_batch":
        ordered.remove("analyze_batch")
        ordered.insert(0, "analyze_batch")

    if "generate_report" not in ordered:
        ordered.append("generate_report")
    elif ordered[-1] != "generate_report":
        ordered.remove("generate_report")
        ordered.append("generate_report")

    if len(ordered) > MAX_PLAN_STEPS:
        ordered = ordered[: MAX_PLAN_STEPS - 1] + ["generate_report"]

    return AgentPlan(
        route=route,
        reasoning=plan.reasoning,
        steps=ordered,
        follow_up_question=None,
    )


class AgentPlanner:
    """Solicita el plan al LLM y valida su viabilidad."""

    def __init__(self, llm_service: Any):
        self.llm_service = llm_service

    def create_plan(self, *, message: str, comments: list[str]) -> AgentPlan:
        has_comments = len(comments) > 0
        raw_plan = self.llm_service.plan(
            message=message,
            has_comments=has_comments,
            comment_count=len(comments),
        )
        return validate_and_normalize_plan(raw_plan, has_comments=has_comments)

