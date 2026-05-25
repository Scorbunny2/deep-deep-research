import asyncio

from deep_research.models import ResearchState
from deep_research.review import (
    RedBlueReviewer,
    parse_blue_revision_payload,
    parse_json_object,
    parse_red_review_payload,
)
from deep_research.review.models import RedReview


def test_parse_json_object_fallbacks():
    assert parse_json_object('{"score": 1}')["score"] == 1
    assert parse_json_object('```json\n{"score": 0.8}\n```')["score"] == 0.8
    assert parse_json_object('prefix {"score": 0.7} suffix')["score"] == 0.7
    assert parse_json_object("not json")["issues"][0]["type"] == "parse_error"


def test_red_review_three_layer_fallback_normalizes_schema():
    payload = parse_red_review_payload(
        'prefix {"score": "0.7", "passed": false, "issues": '
        '[{"severity": "bad", "problem": "Missing source", "suggested_fix": "Add one"}]} suffix'
    )

    assert payload["score"] == 0.7
    assert payload["issues"][0]["severity"] == "medium"
    assert payload["issues"][0]["suggestedFix"] == "Add one"


def test_blue_revision_three_layer_fallback_uses_report_aliases_and_default():
    payload = parse_blue_revision_payload(
        '```json\n{"actions":[{"op":"edit","reason":"x"}],"revised_report":"fixed"}\n```',
        fallback_report="draft",
    )
    broken = parse_blue_revision_payload("not json", fallback_report="draft")

    assert payload["actions"][0]["op"] == "VERIFY"
    assert payload["revisedReport"] == "fixed"
    assert broken["revisedReport"] == "draft"


class FakeReviewer(RedBlueReviewer):
    def __init__(self):
        self.threshold = 0.85
        self.max_rounds = 2
        self.min_improvement = 0.02
        self.calls = 0

    async def _red_review(self, state, output, *, mode):
        self.calls += 1
        if "fixed" in output:
            return RedReview.model_validate({"score": 0.9, "passed": True, "issues": []})
        return RedReview.model_validate(
            {
                "score": 0.6,
                "passed": False,
                "issues": [
                    {
                        "type": "citation",
                        "severity": "high",
                        "problem": "Missing source.",
                        "suggestedFix": "Add source.",
                    }
                ],
            }
        )

    async def _blue_revise(self, state, output, review, *, mode):
        return output + " fixed"


def test_red_blue_review_revises_until_passed():
    state = ResearchState(
        user_query="Research",
        current_goal="Research",
        breadth=1,
        depth=1,
        learnings=["Fact"],
        visited_urls=["https://example.com"],
    )
    reviewer = FakeReviewer()

    output, review = asyncio.run(reviewer.review_and_revise(state, "draft", mode="report"))

    assert output == "draft fixed"
    assert review.passed
    assert reviewer.calls == 2
