"""Estructuras de estado, plan y trazabilidad del agente."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RouteType = Literal[
    "full_analysis",
    "opportunities_only",
    "insights_only",
    "needs_info",
    "out_of_scope",
]

ALLOWED_TOOLS: tuple[str, ...] = (
    "analyze_batch",
    "calculate_opportunity_score",
    "group_comment_topics",
    "detect_objections",
    "generate_strategy",
    "generate_report",
)

MAX_PLAN_STEPS = 6
MAX_TOOL_CALLS = 8
MAX_MESSAGE_CHARS = 1000


class PlannedStep(BaseModel):
    tool: str
    reason: str


class AgentPlan(BaseModel):
    route: RouteType
    reasoning: str
    steps: list[str] = Field(default_factory=list)
    follow_up_question: str | None = None


class StrategyRecommendation(BaseModel):
    target_comment: str | None = None
    action: str
    suggested_reply: str | None = None


class StrategyOutput(BaseModel):
    summary: str
    recommendations: list[StrategyRecommendation] = Field(default_factory=list)
    suggested_posts: list[str] = Field(default_factory=list)


class ToolExecutionRecord(BaseModel):
    step: int
    tool: str
    arguments: dict
    status: Literal["ok", "error"]
    duration_ms: float
    result_summary: dict | None = None
    error: str | None = None

