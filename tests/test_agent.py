"""Pruebas reproducibles de los 5 escenarios obligatorios del agente."""

from threading import Event

import pytest
from fastapi.testclient import TestClient

from api.agent import get_orchestrator
from api.main import app
from api.service import ModelService
from src.agent.orchestrator import IntelligenceOrchestrator
from src.agent.state import (
    AnalysisCancelled,
    AgentPlan,
    ProjectDocAnswer,
    StrategyOutput,
    StrategyRecommendation,
)
from src.config import MODEL_PATH
from tests.test_tools import DisconnectedModelService, FakeModelService


class FakeGeminiLLM:
    """Simula decisiones estructuradas de Gemini para pruebas reproducibles sin red."""

    def is_configured(self) -> bool:
        return True

    def plan(self, *, message: str, has_comments: bool, comment_count: int) -> AgentPlan:
        low = message.lower()
        if "documentación del proyecto" in low or "patrones agénticos" in low:
            return AgentPlan(
                route="project_docs",
                reasoning="La consulta solicita información documentada sobre el proyecto.",
                steps=["retrieve_project_docs", "answer_from_docs", "generate_report"],
            )
        if any(k in low for k in ("capital de francia", "receta", "clima", "chiste")):
            return AgentPlan(
                route="out_of_scope",
                reasoning="La consulta no corresponde al dominio de ventas ni análisis de comentarios.",
                steps=[],
                follow_up_question="Solo atiendo análisis comerciales de comentarios y oportunidades de venta.",
            )
        if not has_comments:
            return AgentPlan(
                route="needs_info",
                reasoning="El usuario solicita analizar comentarios pero no adjuntó ninguno.",
                steps=[],
                follow_up_question="Por favor enviá los comentarios (en texto o CSV) para poder analizarlos.",
            )
        if "solo" in low and "oportunidad" in low:
            return AgentPlan(
                route="opportunities_only",
                reasoning="El usuario pidió priorizar únicamente oportunidades de venta.",
                steps=["analyze_batch", "calculate_opportunity_score", "generate_strategy", "generate_report"],
            )
        return AgentPlan(
            route="full_analysis",
            reasoning="El usuario solicitó un análisis comercial completo.",
            steps=[
                "analyze_batch",
                "calculate_opportunity_score",
                "group_comment_topics",
                "detect_objections",
                "generate_strategy",
                "generate_report",
            ],
        )

    def strategize(self, *, message: str, findings: dict) -> StrategyOutput:
        top = findings.get("top_opportunities", [])
        target = top[0]["texto"] if top else None
        return StrategyOutput(
            summary=f"Análisis generado sobre {sum(findings['distribution'].values())} comentarios reales.",
            recommendations=[
                StrategyRecommendation(
                    target_comment=target,
                    action="Responder primero a las señales de Pedido con enlace/QR de pago.",
                    suggested_reply="¡Hola! Claro que sí, te lo separamos ahora mismo. ¿Te pasamos nuestro QR?",
                )
            ],
            suggested_posts=["Publicar tabla de precios, tallas disponibles y costos de envío."],
        )

    def answer_from_documents(self, *, question: str, documents: list[dict]) -> ProjectDocAnswer:
        return ProjectDocAnswer(answer=f"Respuesta respaldada por {len(documents)} fragmentos.")


def _real_or_fake_model():
    if MODEL_PATH.exists():
        svc = ModelService()
        svc.load()
        if svc.loaded:
            return svc
    return FakeModelService()


def test_analisis_cancelado_no_inicia_planificacion():
    cancellation_event = Event()
    cancellation_event.set()
    orch = IntelligenceOrchestrator(model_service=FakeModelService(), llm_service=FakeGeminiLLM())

    with pytest.raises(AnalysisCancelled):
        orch.run(
            message="Analiza estos comentarios",
            comments=["Quiero comprar uno"],
            cancellation_event=cancellation_event,
        )


def test_consulta_documental_usa_rag_sin_comentarios():
    orch = IntelligenceOrchestrator(model_service=FakeModelService(), llm_service=FakeGeminiLLM())
    report = orch.run(
        message="Según la documentación del proyecto, ¿qué patrones agénticos implementa el agente?",
        comments=[],
    )

    assert report["status"] == "success"
    assert report["route"] == "project_docs"
    assert report["classification"] is None
    assert report["sources"]
    assert "rag" in report["execution"]["patterns"]
    assert [step["tool"] for step in report["execution"]["tools_executed"]] == [
        "retrieve_project_docs",
        "answer_from_docs",
        "generate_report",
    ]


def test_escenario_1_analisis_completo_valido():
    orch = IntelligenceOrchestrator(model_service=_real_or_fake_model(), llm_service=FakeGeminiLLM())
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/agent/chat", json={
            "message": "Analiza estos comentarios y dime qué oportunidades y objeciones hay",
            "comments": [
                "Quiero comprar 2 en talla M ya porfa!",
                "¿Cuánto cuesta?",
                "El envío es demasiado caro",
            ],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert data["route"] == "full_analysis"
        assert data["comments_count"] == 3
        assert len(data["opportunities"]) >= 1
        assert len(data["recommendations"]) >= 1
        assert data["execution"]["patterns"] == ["planning", "tool_use"]
        executed_tools = [t["tool"] for t in data["execution"]["tools_executed"]]
        assert executed_tools[0] == "analyze_batch"
        assert "detect_objections" in executed_tools
    finally:
        app.dependency_overrides.clear()


def test_escenario_2_ruta_especializada_solo_oportunidades():
    orch = IntelligenceOrchestrator(model_service=_real_or_fake_model(), llm_service=FakeGeminiLLM())
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/agent/chat", json={
            "message": "Solo prioriza las oportunidades de compra",
            "comments": ["Mío talla L ya!", "¿Hacen envíos?", "Hola jaja"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert data["route"] == "opportunities_only"
        executed_tools = [t["tool"] for t in data["execution"]["tools_executed"]]
        assert "calculate_opportunity_score" in executed_tools
        assert "group_comment_topics" not in executed_tools
    finally:
        app.dependency_overrides.clear()


def test_escenario_3_solicitud_incompleta_sin_comentarios():
    orch = IntelligenceOrchestrator(model_service=_real_or_fake_model(), llm_service=FakeGeminiLLM())
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/agent/chat", json={
            "message": "Analiza mis comentarios y dime qué mejorar",
            "comments": [],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "needs_info"
        assert data["route"] == "needs_info"
        assert data["execution"]["tools_executed"] == []
        assert "comentarios" in data["summary"].lower()
    finally:
        app.dependency_overrides.clear()


def test_escenario_4_solicitud_fuera_de_alcance():
    orch = IntelligenceOrchestrator(model_service=_real_or_fake_model(), llm_service=FakeGeminiLLM())
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/agent/chat", json={
            "message": "¿Cuál es la capital de Francia?",
            "comments": [],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "out_of_scope"
        assert data["route"] == "out_of_scope"
        assert data["execution"]["tools_executed"] == []
    finally:
        app.dependency_overrides.clear()


def test_escenario_5_fallo_servicio_prediccion():
    orch = IntelligenceOrchestrator(model_service=DisconnectedModelService(), llm_service=FakeGeminiLLM())
    app.dependency_overrides[get_orchestrator] = lambda: orch
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/agent/chat", json={
            "message": "Analiza estos comentarios",
            "comments": ["Quiero comprar uno"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "error"
        assert "no está disponible" in data["summary"].lower()
        assert len(data["execution"]["errors"]) == 1
        assert data["execution"]["tools_executed"][0]["tool"] == "analyze_batch"
        assert data["execution"]["tools_executed"][0]["status"] == "error"
    finally:
        app.dependency_overrides.clear()

