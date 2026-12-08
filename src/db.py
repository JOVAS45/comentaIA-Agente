"""Acceso a PostgreSQL. El esquema vive en db/init.sql."""

import json
import time
from functools import lru_cache

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from src.config import database_url

COLUMNAS_COMENTARIO = ["id", "texto", "clase", "producto", "estilo", "origen"]


@lru_cache
def get_engine() -> Engine | None:
    url = database_url()
    return create_engine(url, pool_pre_ping=True) if url else None


def is_available() -> bool:
    engine = get_engine()
    if engine is None:
        return False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def wait_for_db(timeout_seconds: int = 30, intervalo: float = 1.5) -> bool:
    """Espera a que PostgreSQL acepte conexiones. Útil al arranque, cuando el
    healthcheck de Docker ya pasó pero la primera conexión real todavía falla."""
    engine = get_engine()
    if engine is None:
        return False
    inicio = time.time()
    ultimo_error = None
    while time.time() - inicio < timeout_seconds:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as e:  # noqa: BLE001
            ultimo_error = e
            time.sleep(intervalo)
    print(f"[db] timeout esperando PostgreSQL ({timeout_seconds}s): {ultimo_error}")
    return False


def count_comentarios(engine: Engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM comentarios")).scalar_one()


def replace_comentarios(engine: Engine, df: pd.DataFrame) -> None:
    """Carga el CSV crudo en la base, reemplazando lo que había."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE comentarios"))
        df[COLUMNAS_COMENTARIO].to_sql("comentarios", conn, if_exists="append", index=False)


def read_comentarios(engine: Engine) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text("SELECT * FROM comentarios ORDER BY id"), conn)


def record_training(engine: Engine, run: dict) -> None:
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO entrenamientos (version, modelo, configuracion, cv_f1_macro,
                test_f1_macro, test_accuracy, n_entrenamiento, n_prueba)
            VALUES (:version, :modelo, CAST(:configuracion AS JSONB), :cv_f1_macro,
                :test_f1_macro, :test_accuracy, :n_entrenamiento, :n_prueba)
        """), {**run, "configuracion": json.dumps(run["configuracion"])})


def record_predictions(engine: Engine, rows: list[dict]) -> None:
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO predicciones (texto, clase, probabilidad, probabilidades,
                version_modelo, origen)
            VALUES (:texto, :clase, :probabilidad, CAST(:probabilidades AS JSONB),
                :version_modelo, :origen)
        """), [{**r, "probabilidades": json.dumps(r["probabilidades"])} for r in rows])


def recent_predictions(engine: Engine, limit: int) -> list[dict]:
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT id, fecha, texto, clase, probabilidad, version_modelo, origen
            FROM predicciones ORDER BY fecha DESC, id DESC LIMIT :limit
        """), {"limit": limit})
        return [dict(row._mapping) for row in result]


def training_history(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT version, fecha, modelo, cv_f1_macro, test_f1_macro, test_accuracy
            FROM entrenamientos ORDER BY fecha DESC
        """))
        return [dict(row._mapping) for row in result]


_AGENT_DDL = [
    """
    CREATE TABLE IF NOT EXISTS analyses (
        id              TEXT PRIMARY KEY,
        fecha           TIMESTAMPTZ NOT NULL DEFAULT now(),
        message         TEXT NOT NULL,
        route           TEXT NOT NULL,
        status          TEXT NOT NULL,
        summary         TEXT NOT NULL,
        comments_count  INTEGER NOT NULL DEFAULT 0,
        execution       JSONB NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS opportunities (
        id               SERIAL PRIMARY KEY,
        analysis_id      TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        texto            TEXT NOT NULL,
        clase            TEXT NOT NULL,
        probabilidad     DOUBLE PRECISION NOT NULL,
        score            DOUBLE PRECISION NOT NULL,
        intent_score     DOUBLE PRECISION NOT NULL,
        urgency_score    DOUBLE PRECISION NOT NULL,
        confidence_score DOUBLE PRECISION NOT NULL,
        reason           TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS opportunities_analysis_idx ON opportunities (analysis_id, score DESC)",
    """
    CREATE TABLE IF NOT EXISTS insights (
        id          SERIAL PRIMARY KEY,
        analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        kind        TEXT NOT NULL,
        topic       TEXT NOT NULL,
        detail      TEXT NOT NULL,
        count       INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS recommendations (
        id              SERIAL PRIMARY KEY,
        analysis_id     TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
        target_comment  TEXT,
        action          TEXT NOT NULL,
        suggested_reply TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS agent_logs (
        id              SERIAL PRIMARY KEY,
        analysis_id     TEXT,
        fecha           TIMESTAMPTZ NOT NULL DEFAULT now(),
        request_message TEXT NOT NULL,
        route           TEXT NOT NULL,
        plan            JSONB NOT NULL,
        tools_executed  JSONB NOT NULL,
        errors          JSONB NOT NULL,
        status          TEXT NOT NULL,
        duration_ms     DOUBLE PRECISION NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX IF NOT EXISTS agent_logs_fecha_idx ON agent_logs (fecha DESC)",
]


def ensure_agent_tables(engine: Engine | None) -> None:
    """Crea las tablas del agente si el volumen de Postgres ya existía."""
    if engine is None:
        return
    with engine.begin() as conn:
        for stmt in _AGENT_DDL:
            conn.execute(text(stmt))


def save_agent_analysis(engine: Engine, report: dict) -> None:
    """Persiste un análisis completo, oportunidades, insights, recomendaciones y traza."""
    ensure_agent_tables(engine)
    analysis_id = report["analysis_id"]
    execution = report.get("execution", {})
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO analyses (id, message, route, status, summary, comments_count, execution)
            VALUES (:id, :message, :route, :status, :summary, :comments_count, CAST(:execution AS JSONB))
            ON CONFLICT (id) DO NOTHING
        """), {
            "id": analysis_id,
            "message": report.get("request_message", ""),
            "route": report.get("route", "unknown"),
            "status": report.get("status", "unknown"),
            "summary": report.get("summary", ""),
            "comments_count": report.get("comments_count", 0),
            "execution": json.dumps(execution),
        })

        opps = report.get("opportunities", [])
        if opps:
            conn.execute(text("""
                INSERT INTO opportunities (analysis_id, texto, clase, probabilidad, score,
                    intent_score, urgency_score, confidence_score, reason)
                VALUES (:analysis_id, :texto, :clase, :probabilidad, :score,
                    :intent_score, :urgency_score, :confidence_score, :reason)
            """), [{"analysis_id": analysis_id, **o} for o in opps])

        insights = report.get("customer_insights", [])
        if insights:
            conn.execute(text("""
                INSERT INTO insights (analysis_id, kind, topic, detail, count)
                VALUES (:analysis_id, :kind, :topic, :detail, :count)
            """), [{
                "analysis_id": analysis_id,
                "kind": i.get("kind", "topic"),
                "topic": i.get("topic", ""),
                "detail": i.get("detail", ""),
                "count": int(i.get("count", 1)),
            } for i in insights])

        recs = report.get("recommendations", [])
        if recs:
            conn.execute(text("""
                INSERT INTO recommendations (analysis_id, target_comment, action, suggested_reply)
                VALUES (:analysis_id, :target_comment, :action, :suggested_reply)
            """), [{
                "analysis_id": analysis_id,
                "target_comment": r.get("target_comment"),
                "action": r.get("action", ""),
                "suggested_reply": r.get("suggested_reply"),
            } for r in recs])


def save_agent_log(engine: Engine, log_entry: dict) -> None:
    """Registra la traza de ejecución (ruta, plan, herramientas y errores)."""
    ensure_agent_tables(engine)
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO agent_logs (analysis_id, request_message, route, plan,
                tools_executed, errors, status, duration_ms)
            VALUES (:analysis_id, :request_message, :route, CAST(:plan AS JSONB),
                CAST(:tools_executed AS JSONB), CAST(:errors AS JSONB), :status, :duration_ms)
        """), {
            "analysis_id": log_entry.get("analysis_id"),
            "request_message": log_entry.get("request_message", ""),
            "route": log_entry.get("route", "unknown"),
            "plan": json.dumps(log_entry.get("plan", [])),
            "tools_executed": json.dumps(log_entry.get("tools_executed", [])),
            "errors": json.dumps(log_entry.get("errors", [])),
            "status": log_entry.get("status", "unknown"),
            "duration_ms": float(log_entry.get("duration_ms", 0.0)),
        })


def get_analysis(engine: Engine, analysis_id: str) -> dict | None:
    ensure_agent_tables(engine)
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT id, fecha, message, route, status, summary, comments_count, execution "
            "FROM analyses WHERE id = :id"
        ), {"id": analysis_id}).mappings().first()
        if row is None:
            return None
        opps = conn.execute(text(
            "SELECT texto, clase, probabilidad, score, intent_score, urgency_score, "
            "confidence_score, reason FROM opportunities WHERE analysis_id = :id ORDER BY score DESC"
        ), {"id": analysis_id}).mappings().all()
        ins = conn.execute(text(
            "SELECT kind, topic, detail, count FROM insights WHERE analysis_id = :id"
        ), {"id": analysis_id}).mappings().all()
        recs = conn.execute(text(
            "SELECT target_comment, action, suggested_reply "
            "FROM recommendations WHERE analysis_id = :id"
        ), {"id": analysis_id}).mappings().all()
        return {
            **dict(row),
            "opportunities": [dict(r) for r in opps],
            "customer_insights": [dict(r) for r in ins],
            "recommendations": [dict(r) for r in recs],
        }


def list_opportunities(engine: Engine, limit: int = 30) -> list[dict]:
    ensure_agent_tables(engine)
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT analysis_id, texto, clase, probabilidad, score, intent_score, "
            "urgency_score, confidence_score, reason FROM opportunities "
            "ORDER BY id DESC LIMIT :limit"
        ), {"limit": limit}).mappings().all()
        return [dict(r) for r in rows]


def list_insights(engine: Engine, limit: int = 30) -> list[dict]:
    ensure_agent_tables(engine)
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT analysis_id, kind, topic, detail, count FROM insights "
            "ORDER BY id DESC LIMIT :limit"
        ), {"limit": limit}).mappings().all()
        return [dict(r) for r in rows]


def list_agent_logs(engine: Engine, limit: int = 20) -> list[dict]:
    ensure_agent_tables(engine)
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT id, analysis_id, fecha, request_message, route, plan, "
            "tools_executed, errors, status, duration_ms FROM agent_logs "
            "ORDER BY fecha DESC, id DESC LIMIT :limit"
        ), {"limit": limit}).mappings().all()
        return [dict(r) for r in rows]
