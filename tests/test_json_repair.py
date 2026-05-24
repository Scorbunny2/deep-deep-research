import asyncio
from types import SimpleNamespace

from deep_research.json_repair import parse_json_object, validate_json_model
from deep_research.llm import LLM
from deep_research.schemas import FinalAnswer, FinalReport, SerpQueries


def test_parse_json_object_repairs_common_model_output():
    raw = '```json\n{"queries": [{"query": "A", "researchGoal": "B",}],}\n```'

    parsed = parse_json_object(raw)

    assert parsed["queries"][0]["query"] == "A"


def test_validate_json_model_accepts_repaired_json():
    raw = 'prefix {"queries": [{"query": "LangGraph", "researchGoal": "Compare"}]} suffix'

    result = validate_json_model(raw, SerpQueries)

    assert result.queries[0].research_goal == "Compare"


def test_validate_json_model_accepts_common_query_goal_aliases():
    raw = '{"queries": [{"query": "老D 悬疑 故事", "queryGoal": "查找相关线索"}]}'

    result = validate_json_model(raw, SerpQueries)

    assert result.queries[0].research_goal == "查找相关线索"


def test_validate_json_model_accepts_common_final_output_aliases():
    report = validate_json_model('{"markdown": "# 标题"}', FinalReport)
    answer = validate_json_model('{"answer": "结论"}', FinalAnswer)

    assert report.report_markdown == "# 标题"
    assert answer.exact_answer == "结论"


class FakeCompletions:
    def __init__(self):
        self.calls = 0

    async def create(self, **kwargs):
        self.calls += 1
        if self.calls == 1:
            content = '{"queries": [{"query": "broken", "researchGoal": "missing comma"}'
        else:
            content = '{"queries": [{"query": "fixed", "researchGoal": "valid"}]}'
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )


def test_llm_generate_json_retries_invalid_json():
    completions = FakeCompletions()
    llm = LLM.__new__(LLM)
    llm.settings = SimpleNamespace(model="fake-model")
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    result = asyncio.run(llm.generate_json("plan", SerpQueries))

    assert completions.calls == 2
    assert result.queries[0].query == "fixed"
