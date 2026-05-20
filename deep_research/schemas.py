from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SerpQuery(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(description="The SERP query")
    research_goal: str = Field(
        alias="researchGoal",
        description="The goal for this query and how it advances the research.",
    )


class SerpQueries(BaseModel):
    queries: list[SerpQuery]


class ProcessedSearch(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    learnings: list[str]
    follow_up_questions: list[str] = Field(alias="followUpQuestions")


class FeedbackQuestions(BaseModel):
    questions: list[str]


class FinalReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    report_markdown: str = Field(alias="reportMarkdown")


class FinalAnswer(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    exact_answer: str = Field(alias="exactAnswer")
