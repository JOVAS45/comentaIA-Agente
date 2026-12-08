"""Orquestador principal: coordina Planning, Tool Use, Especialistas y Trazabilidad."""

from __future__ import annotations

import time
import uuid
from threading import Event
from typing import Any

from src import db
from src.agent.llm_service import GeminiLLMService, LLMServiceError
from src.agent.planner import AgentPlanner
from src.agent.state import AnalysisCancelled, MAX_MESSAGE_CHARS, MAX_TOOL_CALLS, ToolExecutionRecord
from src.specialists.customer_insights import CustomerInsightsAnalyst
from src.specialists.opportunity import OpportunityAnalyst
from src.specialists.sales_strategist import SalesStrategist
from src.tools.classifier import ClassifierUnavailableError, analyze_batch
from src.tools.project_rag import ProjectKnowledgeError, retrieve_project_docs
from src.tools.report_generator import generate_report


class IntelligenceOrchestrator:
    """Agente ComentaVentaAI Intelligence (Planning + Tool Use)."""

    def __init__(self, model_service: Any, llm_service: Any | None = None):
        self.model_service = model_service
        self.llm_service = llm_service or GeminiLLMService()
        self.planner = AgentPlanner(self.llm_service)
        self.opportunity_analyst = OpportunityAnalyst()
        self.insights_analyst = CustomerInsightsAnalyst()
        self.strategist = SalesStrategist(self.llm_service)

    def run(
        self,
        *,
        message: str,
        comments: list[str] | None = None,
        cancellation_event: Event | None = None,
    ) -> dict:
        started = time.perf_counter()
        analysis_id = f"AN-{uuid.uuid4().hex[:8].upper()}"
        clean_message = (message or "").strip()
        raw_comments = [c for c in (comments or []) if str(c).strip()]

        if not clean_message:
            raise ValueError("La solicitud no puede estar vacía.")
        if len(clean_message) > MAX_MESSAGE_CHARS:
            raise ValueError(f"La solicitud supera el máximo de {MAX_MESSAGE_CHARS} caracteres.")

        self._raise_if_cancelled(cancellation_event)
        tools_executed: list[ToolExecutionRecord] = []
        errors: list[dict] = []

        # --- PATRÓN 1: PLANNING ---
        try:
            plan = self.planner.create_plan(message=clean_message, comments=raw_comments)
        except LLMServiceError as exc:
            self._raise_if_cancelled(cancellation_event)
            errors.append({"stage": "planning", "error": str(exc)})
            return self._finalize_error(
                analysis_id=analysis_id,
                message=clean_message,
                route="planning_error",
                plan_steps=[],
                tools_executed=tools_executed,
                errors=errors,
                summary=str(exc),
                started=started,
            )

        self._raise_if_cancelled(cancellation_event)

        # Rutas tempranas decididas por el LLM (sin inventar herramientas ni predicciones).
        if plan.route in ("needs_info", "out_of_scope"):
            report = generate_report(
                analysis_id=analysis_id,
                status=plan.route,
                request_message=clean_message,
                route=plan.route,
                summary=plan.follow_up_question or plan.reasoning,
                classification=None,
                opportunities=[],
                insights=[],
                objections=[],
                recommendations=[],
                suggested_posts=[],
                execution=self._execution_payload(plan.route, plan.reasoning, plan.steps, tools_executed, errors),
            )
            self._raise_if_cancelled(cancellation_event)
            self._persist_safe(report, plan.steps, tools_executed, errors, started)
            return report

        # --- PATRÓN 2: TOOL USE ---
        classification: dict | None = None
        opportunities: list[dict] = []
        insights: list[dict] = []
        objections: list[dict] = []
        recommendations: list[dict] = []
        suggested_posts: list[str] = []
        project_documents: list[dict] = []
        project_sources: list[dict] = []
        summary = ""

        for idx, tool_name in enumerate(plan.steps[:MAX_TOOL_CALLS], start=1):
            self._raise_if_cancelled(cancellation_event)
            t0 = time.perf_counter()
            try:
                if tool_name == "analyze_batch":
                    classification = analyze_batch(self.model_service, raw_comments)
                    summary_payload = {
                        "total": classification["total"],
                        "distribution": classification["distribution"],
                        "skipped_count": len(classification["skipped"]),
                        "model": classification["model"],
                    }
                elif tool_name == "calculate_opportunity_score":
                    assert classification is not None
                    opp_res = self.opportunity_analyst.analyze(classification["items"])
                    opportunities = opp_res["opportunities"]
                    summary_payload = {
                        "total_detected": opp_res["total_detected"],
                        "high_priority_count": opp_res["high_priority_count"],
                    }
                elif tool_name == "group_comment_topics":
                    assert classification is not None
                    ins_res = self.insights_analyst.analyze(classification["items"])
                    insights = ins_res["insights"]
                    # También preparamos objeciones si el paso separado no está en el plan.
                    if "detect_objections" not in plan.steps:
                        objections = ins_res["objections"]
                    summary_payload = {
                        "insights_count": len(insights),
                        "frequent_questions": len(ins_res["frequent_questions"]),
                    }
                elif tool_name == "detect_objections":
                    assert classification is not None
                    ins_res = self.insights_analyst.analyze(classification["items"])
                    objections = ins_res["objections"]
                    summary_payload = {
                        "objection_categories": len(objections),
                        "total_objections": sum(o["count"] for o in objections),
                    }
                elif tool_name == "generate_strategy":
                    assert classification is not None
                    strat = self.strategist.recommend(
                        message=clean_message,
                        route=plan.route,
                        distribution=classification["distribution"],
                        opportunities=opportunities,
                        insights=insights,
                        objections=objections,
                    )
                    summary = strat.summary
                    recommendations = [r.model_dump() for r in strat.recommendations]
                    suggested_posts = list(strat.suggested_posts)
                    summary_payload = {
                        "recommendations_count": len(recommendations),
                        "suggested_posts_count": len(suggested_posts),
                    }
                elif tool_name == "retrieve_project_docs":
                    project_documents = retrieve_project_docs(clean_message)
                    project_sources = [
                        {
                            "file": doc["file"],
                            "section": doc["section"],
                            "excerpt": doc["excerpt"],
                            "score": doc["score"],
                        }
                        for doc in project_documents
                    ]
                    summary_payload = {
                        "documents_found": len(project_documents),
                        "sources": [
                            {"file": source["file"], "section": source["section"]}
                            for source in project_sources
                        ],
                    }
                elif tool_name == "answer_from_docs":
                    if project_documents:
                        answer = self.llm_service.answer_from_documents(
                            question=clean_message,
                            documents=project_documents,
                        )
                        summary = answer.answer
                    else:
                        summary = (
                            "No encontré información pertinente en la documentación del proyecto "
                            "para responder esa pregunta."
                        )
                    summary_payload = {
                        "answered_from_sources": bool(project_documents),
                        "source_count": len(project_sources),
                    }
                elif tool_name == "generate_report":
                    summary_payload = {
                        "analysis_id": analysis_id,
                        "status": "success",
                        "source_count": len(project_sources),
                    }
                else:
                    raise ValueError(f"Herramienta no permitida: {tool_name}")

                self._raise_if_cancelled(cancellation_event)
                tools_executed.append(ToolExecutionRecord(
                    step=idx,
                    tool=tool_name,
                    arguments=self._safe_args(tool_name, raw_comments),
                    status="ok",
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                    result_summary=summary_payload,
                ))
            except (ClassifierUnavailableError, ProjectKnowledgeError, LLMServiceError, ValueError) as exc:
                err_msg = str(exc)
                tools_executed.append(ToolExecutionRecord(
                    step=idx,
                    tool=tool_name,
                    arguments=self._safe_args(tool_name, raw_comments),
                    status="error",
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                    error=err_msg,
                ))
                errors.append({"step": idx, "tool": tool_name, "error": err_msg})
                return self._finalize_error(
                    analysis_id=analysis_id,
                    message=clean_message,
                    route=plan.route,
                    plan_steps=plan.steps,
                    tools_executed=tools_executed,
                    errors=errors,
                    summary=err_msg,
                    started=started,
                )

        if not summary:
            summary = f"Se analizaron {classification['total'] if classification else 0} comentarios en la ruta {plan.route}."

        report = generate_report(
            analysis_id=analysis_id,
            status="success",
            request_message=clean_message,
            route=plan.route,
            summary=summary,
            classification=classification,
            opportunities=opportunities,
            insights=insights,
            objections=objections,
            recommendations=recommendations,
            suggested_posts=suggested_posts,
            execution=self._execution_payload(
                plan.route,
                plan.reasoning,
                plan.steps,
                tools_executed,
                errors,
                sources=project_sources,
            ),
            sources=project_sources,
        )
        self._raise_if_cancelled(cancellation_event)
        self._persist_safe(report, plan.steps, tools_executed, errors, started)
        return report

    @staticmethod
    def _raise_if_cancelled(cancellation_event: Event | None) -> None:
        if cancellation_event is not None and cancellation_event.is_set():
            raise AnalysisCancelled

    @staticmethod
    def _safe_args(tool_name: str, comments: list[str]) -> dict:
        if tool_name == "analyze_batch":
            return {"comments_count": len(comments)}
        if tool_name in ("retrieve_project_docs", "answer_from_docs"):
            return {"source": "project_documentation"}
        return {"source": "classified_items"}

    @staticmethod
    def _execution_payload(
        route: str,
        reasoning: str,
        plan_steps: list[str],
        tools_executed: list[ToolExecutionRecord],
        errors: list[dict],
        sources: list[dict] | None = None,
    ) -> dict:
        patterns = ["planning", "tool_use"]
        if route == "project_docs":
            patterns.append("rag")
        return {
            "patterns": patterns,
            "route": route,
            "planning_reasoning": reasoning,
            "plan": plan_steps,
            "tools_executed": [t.model_dump() for t in tools_executed],
            "errors": errors,
            "sources": sources or [],
        }

    def _finalize_error(
        self,
        *,
        analysis_id: str,
        message: str,
        route: str,
        plan_steps: list[str],
        tools_executed: list[ToolExecutionRecord],
        errors: list[dict],
        summary: str,
        started: float,
    ) -> dict:
        report = generate_report(
            analysis_id=analysis_id,
            status="error",
            request_message=message,
            route=route,
            summary=summary,
            classification=None,
            opportunities=[],
            insights=[],
            objections=[],
            recommendations=[],
            suggested_posts=[],
            execution=self._execution_payload(route, summary, plan_steps, tools_executed, errors),
        )
        self._persist_safe(report, plan_steps, tools_executed, errors, started)
        return report

    def _persist_safe(
        self,
        report: dict,
        plan_steps: list[str],
        tools_executed: list[ToolExecutionRecord],
        errors: list[dict],
        started: float,
    ) -> None:
        engine = db.get_engine()
        if engine is None:
            return
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        try:
            if report["status"] == "success":
                db.save_agent_analysis(engine, report)
            db.save_agent_log(engine, {
                "analysis_id": report["analysis_id"],
                "request_message": report["request_message"],
                "route": report["route"],
                "plan": plan_steps,
                "tools_executed": [t.model_dump() for t in tools_executed],
                "errors": errors,
                "status": report["status"],
                "duration_ms": duration_ms,
            })
        except Exception:  # noqa: BLE001
            # Nunca romper una respuesta por fallo de log/BD.
            pass

