from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EventType(str, Enum):
    TASK_START = "task_start"
    TOOL_STEP = "tool_step"
    TASK_END = "task_end"
    OPTIMIZATION_STEP = "optimization_step"


class Importance(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ChatEvent(BaseModel):
    id: str
    step_number: int
    event_type: EventType
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    data: dict[str, Any] = Field(default_factory=dict)
    agent_name: str | None = None
    session_id: str | None = None
    task_id: str | None = None
    run_id: str | None = None

    def __str__(self) -> str:
        return (
            "<chat_event>\n"
            f"ID: {self.id}\n"
            f"Step Number: {self.step_number}\n"
            f"Event Type: {self.event_type.value}\n"
            f"Timestamp: {self.timestamp}\n"
            f"Agent Name: {self.agent_name or ''}\n"
            f"Session ID: {self.session_id or ''}\n"
            f"Task ID: {self.task_id or ''}\n"
            f"Run ID: {self.run_id or ''}\n"
            f"Data: {json.dumps(self.data, ensure_ascii=False)}\n"
            "</chat_event>"
        )


class Summary(BaseModel):
    id: str
    importance: Importance = Importance.MEDIUM
    content: str
    source_event_id: str | None = None

    def __str__(self) -> str:
        return (
            "<summary>\n"
            f"ID: {self.id}\n"
            f"Importance: {self.importance.value}\n"
            f"Source Event ID: {self.source_event_id or ''}\n"
            f"Content: {self.content}\n"
            "</summary>"
        )


class Insight(BaseModel):
    id: str
    content: str
    importance: Importance = Importance.MEDIUM
    source_event_id: str | None = None
    tags: list[str] = Field(default_factory=list)

    def __str__(self) -> str:
        return (
            "<insight>\n"
            f"ID: {self.id}\n"
            f"Importance: {self.importance.value}\n"
            f"Source Event ID: {self.source_event_id or ''}\n"
            f"Tags: {self.tags}\n"
            f"Content: {self.content}\n"
            "</insight>"
        )


class CombinedMemoryOutput(BaseModel):
    summaries: list[Summary] = Field(default_factory=list)
    insights: list[Insight] = Field(default_factory=list)


class ProcessDecision(BaseModel):
    should_process: bool
    reasoning: str = ""

