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


class TextReportLLM:
    def __init__(self):
        self.prompt = ""

    async def generate_text(self, prompt):
        self.prompt = prompt
        return "## 结果\n\n搜索服务失败，因此无法验证结论。"


class ReportWithOwnSourcesLLM:
    async def generate_json(self, prompt, schema):
        assert schema is FinalReport
        return FinalReport.model_validate(
            {
                "reportMarkdown": (
                    "## 结果\n\nPython is widely used [S1].\n\n"
                    "---\n\n"
                    "参考来源\n\n"
                    "- [S1] 模型自己写的来源 https://wrong.example"
                )
            }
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


def test_write_final_report_excludes_unreferenced_visited_urls(monkeypatch):
    monkeypatch.setenv("CONTEXT_SIZE", "128000")
    llm = FakeReportLLM()

    output = asyncio.run(
        write_final_report(
            "Research Python",
            ["Python is widely used for automation."],
            ["https://example.com/python", "https://unused.example/page"],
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

    assert "- [S1] https://example.com/python" in output
    assert "https://unused.example/page" not in output


def test_write_final_report_prefers_markdown_text_and_includes_errors(monkeypatch):
    monkeypatch.setenv("CONTEXT_SIZE", "128000")
    llm = TextReportLLM()

    output = asyncio.run(
        write_final_report(
            "耳机推荐",
            [],
            [],
            errors=["2026年耳机推荐: HTTP 402 Payment Required"],
            llm=llm,
        )
    )

    assert llm.prompt == ""
    assert "研究没有完成" in output
    assert "HTTP 402 Payment Required" in output
    assert "- No citable web sources captured." in output


def test_write_final_report_removes_model_source_section(monkeypatch):
    monkeypatch.setenv("CONTEXT_SIZE", "128000")

    output = asyncio.run(
        write_final_report(
            "Research Python",
            ["Python is widely used."],
            ["https://example.com/python"],
            llm=ReportWithOwnSourcesLLM(),
        )
    )

    assert "模型自己写的来源" not in output
    assert "---\n\n## Sources" not in output
    assert output.count("## Sources") == 1
    assert "- No citable web sources captured." in output
