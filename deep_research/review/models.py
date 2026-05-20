from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RedIssue(BaseModel):
    type: str = "quality"
    severity: str = "medium"
    claim: str = ""
    problem: str
    suggested_fix: str = Field(alias="suggestedFix", default="")


class RedReview(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    score: float = 0.0
    passed: bool = False
    issues: list[RedIssue] = Field(default_factory=list)


class BlueAction(BaseModel):
    op: str
    target: str = ""
    reason: str = ""
    replacement: str = ""


class BlueRevision(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    actions: list[BlueAction] = Field(default_factory=list)
    revised_report: str = Field(alias="revisedReport")
