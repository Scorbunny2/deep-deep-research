import asyncio

from deep_research.models import EvidenceChunk
from deep_research.schemas import FinalReport
from deep_research.writer import write_final_report


class FakeReportLLM:
    def __init__(self):
        self.prompt = ""

    async def generate_json(self, prompt, schema):
        assert schema is FinalReport
        self.prompt = prompt
        return FinalReport.model_validate(
            {"reportMarkdown": "Python is widely used for automation [S1]."}
        )


def test_write_final_report_includes_source_ids_in_prompt_and_sources(monkeypatch):
    monkeypatch.setenv("CONTEXT_SIZE", "128000")
    llm = FakeReportLLM()

    output = asyncio.run(
        write_final_report(
            "Research Python",
            ["Python is widely used for automation."],
            ["https://example.com/python"],
            evidence=[
                EvidenceChunk(
                    claim="Python is widely used for automation.",
                    source_url="https://example.com/python",
                    quote="Python is widely used for automation.",
                    source_index=1,
                )
            ],
            llm=llm,
        )
    )

    assert "Use inline citations" in llm.prompt
    assert "[S1] Python is widely used for automation." in llm.prompt
    assert "Quote: Python is widely used for automation." in llm.prompt
    assert "Python is widely used for automation [S1]." in output
    assert "- [S1] https://example.com/python" in output
