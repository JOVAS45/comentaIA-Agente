"""Endpoints REST v1 para el agente ComentaVentaAI Intelligence."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src import db
from src.agent.llm_service import GeminiLLMService
from src.agent.orchestrator import IntelligenceOrchestrator
from src.agent.state import MAX_MESSAGE_CHARS
from src.tools.classifier import MAX_BATCH_COMMENTS

MAX_FILE_BYTES = 1_000_000

router = APIRouter(prefix="/api/v1", tags=["agente-ia"])


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "examples": [{
            "message": "Analiza estos comentarios y dime qué oportunidades de venta existen",
            "comments": [
                "¿Cuánto cuesta?",
                "Quiero comprar, ¿cómo hago?",
                "¿Tiene garantía?",
                "El envío es demasiado caro",
            ],
        }]
    })

    message: str = Field(description=f"Solicitud para el agente (1 a {MAX_MESSAGE_CHARS} caracteres).")
    comments: list[str] = Field(default_factory=list, description="Comentarios a analizar.")

    @field_validator("message")
    @classmethod
    def check_message(cls, value: str) -> str:
        clean = (value or "").strip()
        if not clean:
            raise ValueError("La solicitud no puede estar vacía.")
        if len(clean) > MAX_MESSAGE_CHARS:
            raise ValueError(f"La solicitud supera el máximo de {MAX_MESSAGE_CHARS} caracteres.")
        return clean

    @field_validator("comments")
    @classmethod
    def check_comments_limit(cls, value: list[str]) -> list[str]:
        if len(value) > MAX_BATCH_COMMENTS:
            raise ValueError(f"El máximo permitido por análisis es {MAX_BATCH_COMMENTS} comentarios.")
        return value


def get_orchestrator() -> IntelligenceOrchestrator:
    """Dependencia inyectable para facilitar pruebas reproducibles."""
    from api.main import service
    return IntelligenceOrchestrator(model_service=service, llm_service=GeminiLLMService())


def _require_db():
    engine = db.get_engine()
    if engine is None:
        raise HTTPException(503, "La base de datos no está configurada (DATABASE_URL).")
    return engine


@router.get("/agent/status")
def agent_status(orchestrator: IntelligenceOrchestrator = Depends(get_orchestrator)):
    """Estado del agente: disponibilidad de Gemini y del clasificador del primer parcial."""
    llm = orchestrator.llm_service
    return {
        "llm_provider": "gemini",
        "llm_configured": llm.is_configured(),
        "llm_model": getattr(llm, "model", "gemini-3.5-flash-lite"),
        "classifier_loaded": bool(getattr(orchestrator.model_service, "loaded", False)),
        "patterns": ["planning", "tool_use"],
    }


@router.post("/agent/chat")
def agent_chat(
    request: AgentChatRequest,
    orchestrator: IntelligenceOrchestrator = Depends(get_orchestrator),
):
    """Ejecuta el flujo agéntico completo (Planning + Tool Use + Especialistas)."""
    try:
        return orchestrator.run(message=request.message, comments=request.comments)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/analysis/batch")
async def analysis_batch(
    archivo: UploadFile = File(description="Archivo .csv (columna 'texto') o .txt (una línea por comentario)."),
    message: str = Form("Analiza estos comentarios y dime oportunidades, objeciones y recomendaciones"),
    orchestrator: IntelligenceOrchestrator = Depends(get_orchestrator),
):
    """Ejecuta el agente sobre un lote cargado en CSV o TXT."""
    name = (archivo.filename or "").lower()
    if not name.endswith((".txt", ".csv")):
        raise HTTPException(422, "Formato no soportado: subí un .txt o un .csv con columna 'texto'.")

    content = await archivo.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(413, "El archivo supera el máximo de 1 MB.")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "El archivo debe estar codificado en UTF-8.") from None

    if name.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(decoded))
        if "texto" not in (reader.fieldnames or []):
            raise HTTPException(422, "El CSV debe tener una columna llamada 'texto'.")
        rows = [row["texto"] or "" for row in reader]
    else:
        rows = [line for line in decoded.splitlines() if line.strip()]

    if len(rows) > MAX_BATCH_COMMENTS:
        raise HTTPException(413, f"El archivo tiene {len(rows)} comentarios; el máximo es {MAX_BATCH_COMMENTS}.")

    try:
        return orchestrator.run(message=message, comments=rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/analysis/{analysis_id}")
def get_analysis_by_id(analysis_id: str):
    """Consulta un análisis almacenado por su ID."""
    engine = _require_db()
    record = db.get_analysis(engine, analysis_id)
    if record is None:
        raise HTTPException(404, f"No se encontró el análisis {analysis_id}.")
    return record


@router.get("/reports/{analysis_id}")
def get_report_by_id(analysis_id: str):
    """Devuelve la vista ejecutiva de un informe guardado."""
    engine = _require_db()
    record = db.get_analysis(engine, analysis_id)
    if record is None:
        raise HTTPException(404, f"No se encontró el informe {analysis_id}.")
    return {
        "analysis_id": record["id"],
        "fecha": record["fecha"],
        "status": record["status"],
        "route": record["route"],
        "summary": record["summary"],
        "comments_count": record["comments_count"],
        "opportunities": record["opportunities"],
        "customer_insights": record["customer_insights"],
        "recommendations": record["recommendations"],
    }


@router.get("/opportunities")
def get_opportunities(limit: int = Query(30, ge=1, le=200)):
    """Lista las oportunidades comerciales detectadas recientemente."""
    engine = _require_db()
    return db.list_opportunities(engine, limit=limit)


@router.get("/insights")
def get_insights(limit: int = Query(30, ge=1, le=200)):
    """Lista los hallazgos y señales comerciales recientes."""
    engine = _require_db()
    return db.list_insights(engine, limit=limit)


@router.get("/agent/logs")
def get_agent_logs(limit: int = Query(20, ge=1, le=100)):
    """Historial de trazas del agente (ruta, plan, herramientas y errores)."""
    engine = _require_db()
    return db.list_agent_logs(engine, limit=limit)

