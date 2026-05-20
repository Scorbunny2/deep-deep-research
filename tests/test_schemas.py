from deep_research.schemas import ProcessedSearch, SerpQuery


def test_schema_accepts_camel_case_aliases():
    query = SerpQuery.model_validate(
        {"query": "deep research", "researchGoal": "Understand implementation quality"}
    )
    processed = ProcessedSearch.model_validate(
        {"learnings": ["A"], "followUpQuestions": ["What next?"]}
    )

    assert query.research_goal == "Understand implementation quality"
    assert processed.follow_up_questions == ["What next?"]


def test_schema_accepts_snake_case_names():
    query = SerpQuery.model_validate(
        {"query": "deep research", "research_goal": "Understand implementation quality"}
    )
    processed = ProcessedSearch.model_validate(
        {"learnings": ["A"], "follow_up_questions": ["What next?"]}
    )

    assert query.research_goal == "Understand implementation quality"
    assert processed.follow_up_questions == ["What next?"]
