"""Cliente de Google Gemini para decisiones de planificación y estrategia."""

from __future__ import annotations

import json
import os
import time

from pydantic import BaseModel, Field

from src.agent.prompts import PLANNER_SYSTEM_PROMPT, RAG_SYSTEM_PROMPT, STRATEGIST_SYSTEM_PROMPT
from src.agent.state import AgentPlan, ProjectDocAnswer, RouteType, StrategyOutput


class LLMServiceError(RuntimeError):
    """Error al invocar el modelo de lenguaje (o clave no configurada)."""


class _GeminiPlanSchema(BaseModel):
    route: RouteType
    reasoning: str
    steps: list[str] = Field(default_factory=list)
    follow_up_question: str | None = None


class GeminiLLMService:
    """Encapsula llamadas estructuradas a Google Gemini."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self._explicit_api_key = api_key
        self._explicit_model = model

    @property
    def api_key(self) -> str:
        return (self._explicit_api_key if self._explicit_api_key is not None
                else os.getenv("GEMINI_API_KEY", "")).strip()

    @property
    def model(self) -> str:
        return (self._explicit_model if self._explicit_model is not None
                else os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")).strip() or "gemini-3.5-flash-lite"

    def is_configured(self) -> bool:
        key = self.api_key
        return bool(key) and key != "tu_api_key_de_gemini_aqui"

    def _client(self):
        if not self.is_configured():
            raise LLMServiceError(
                "GEMINI_API_KEY no está configurada. Definila en el archivo .env "
                "para habilitar la toma de decisiones con Gemini."
            )
        from google import genai
        return genai.Client(api_key=self.api_key)

    def _generate_json(self, system_prompt: str, user_prompt: str, schema: type[BaseModel]) -> BaseModel:
        from google.genai import types

        client = self._client()
        candidates = [self.model] + [
            m for m in ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-flash-latest")
            if m != self.model
        ]
        last_exc: Exception | None = None
        response = None
        for model_name in candidates:
            for attempt in range(2):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=0.1,
                            response_mime_type="application/json",
                            response_schema=schema,
                        ),
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    msg = str(exc)
                    if ("503" in msg or "UNAVAILABLE" in msg or "429" in msg) and attempt == 0:
                        time.sleep(1.0)
                        continue
                    if "503" in msg or "UNAVAILABLE" in msg or "404" in msg or "NOT_FOUND" in msg:
                        break
                    raise LLMServiceError(f"Error al consultar Gemini ({model_name}): {exc}") from exc
            if response is not None:
                break

        if response is None:
            raise LLMServiceError(f"Error al consultar Gemini ({self.model}): {last_exc}") from last_exc

        if getattr(response, "parsed", None) is not None:
            return response.parsed
        raw = getattr(response, "text", None) or ""
        try:
            return schema.model_validate_json(raw)
        except Exception as exc:  # noqa: BLE001
            raise LLMServiceError(f"Gemini devolvió una respuesta no estructurada: {exc}") from exc

    def plan(self, *, message: str, has_comments: bool, comment_count: int) -> AgentPlan:
        user_prompt = json.dumps({
            "user_message": message,
            "has_comments": has_comments,
            "comment_count": comment_count,
        }, ensure_ascii=False)
        parsed = self._generate_json(PLANNER_SYSTEM_PROMPT, user_prompt, _GeminiPlanSchema)
        return AgentPlan.model_validate(parsed.model_dump())

    def strategize(self, *, message: str, findings: dict) -> StrategyOutput:
        user_prompt = json.dumps({
            "user_message": message,
            "findings": findings,
        }, ensure_ascii=False)
        parsed = self._generate_json(STRATEGIST_SYSTEM_PROMPT, user_prompt, StrategyOutput)
        return StrategyOutput.model_validate(parsed.model_dump())

    def answer_from_documents(self, *, question: str, documents: list[dict]) -> ProjectDocAnswer:
        user_prompt = json.dumps({
            "question": question,
            "documents": [
                {"file": doc["file"], "section": doc["section"], "excerpt": doc["excerpt"]}
                for doc in documents
            ],
        }, ensure_ascii=False)
        parsed = self._generate_json(RAG_SYSTEM_PROMPT, user_prompt, ProjectDocAnswer)
        return ProjectDocAnswer.model_validate(parsed.model_dump())

