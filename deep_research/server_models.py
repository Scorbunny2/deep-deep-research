from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class ResearchPlan:
    breadth: int
    depth: int
    mode: Literal["report", "answer"]
    rationale: str


class ResearchPlanDecision(BaseModel):
    needsClarification: bool = Field(
        description="True when the user request is too broad or missing key constraints."
    )
    questions: list[str] = Field(
        default_factory=list,
        description="One to three concise questions to ask before planning.",
    )
    planTitle: str = Field(default="", description="Short user-facing title for the research task.")
    planSummary: str = Field(default="", description="One-sentence summary of what will be researched.")
    steps: list[str] = Field(default_factory=list, description="User-facing research plan steps.")
    rewrittenQuery: str = Field(default="", description="Expanded prompt for the research worker.")
    assumptions: list[str] = Field(default_factory=list, description="Assumptions used if no clarification is needed.")
    suggestedBreadth: int = Field(default=0, description="Recommended search breadth before applying system caps.")
    suggestedDepth: int = Field(default=0, description="Recommended recursive depth before applying system caps.")
    suggestedMode: Literal["report", "answer"] | None = Field(
        default=None,
        description="Recommended output mode.",
    )


class ResearchRequest(BaseModel):
    query: str = Field(min_length=1)
    session_id: str = Field(default="default", min_length=1, alias="sessionId")
    research_query: str | None = Field(default=None, alias="researchQuery")
    planned_breadth: int | None = Field(default=None, alias="plannedBreadth")
    planned_depth: int | None = Field(default=None, alias="plannedDepth")
    planned_mode: Literal["report", "answer"] | None = Field(default=None, alias="plannedMode")


class ChatRequest(BaseModel):
    query: str = Field(min_length=1)
    session_id: str = Field(default="default", min_length=1, alias="sessionId")


class AuthRequest(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=8)
    captcha_id: str | None = Field(default=None, alias="captchaId")
    captcha_answer: str | None = Field(default=None, alias="captchaAnswer")
