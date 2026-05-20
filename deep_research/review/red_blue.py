from __future__ import annotations

import hashlib
import logging

from openai import AsyncOpenAI
from pydantic import ValidationError

from ..llm import LLM
from ..models import ResearchState
from ..prompts import system_prompt
from .json_parser import parse_json_object
from .models import BlueRevision, RedReview

logger = logging.getLogger(__name__)


class RedBlueReviewer:
    def __init__(
        self,
        llm: LLM | None = None,
        *,
        threshold: float = 0.85,
        max_rounds: int = 2,
        min_improvement: float = 0.02,
    ) -> None:
        self.llm = llm or LLM()
        self.threshold = threshold
        self.max_rounds = max_rounds
        self.min_improvement = min_improvement

    async def review_and_revise(
        self,
        state: ResearchState,
        output: str,
        *,
        mode: str = "report",
    ) -> tuple[str, RedReview]:
        current = output
        best_review = await self._red_review(state, current, mode=mode)
        seen_hashes = {_hash_text(current)}
        previous_score = best_review.score

        for _ in range(self.max_rounds):
            if best_review.passed or best_review.score >= self.threshold:
                break
            revised = await self._blue_revise(state, current, best_review, mode=mode)
            revised_hash = _hash_text(revised)
            if revised_hash in seen_hashes:
                logger.warning("Red-Blue review stopped because revision oscillated.")
                break
            seen_hashes.add(revised_hash)

            next_review = await self._red_review(state, revised, mode=mode)
            current = revised
            improvement = next_review.score - previous_score
            best_review = next_review
            if improvement < self.min_improvement:
                break
            previous_score = next_review.score

        return current, best_review

    async def _red_review(self, state: ResearchState, output: str, *, mode: str) -> RedReview:
        sources = "\n".join(f"- {url}" for url in state.visited_urls[:30])
        learnings = "\n".join(f"- {learning}" for learning in state.learnings[:30])
        prompt = (
            "You are the Red Agent in a Red-Blue research quality system. Attack the draft from "
            "the dimensions of factuality, logic consistency, citation quality, coverage, and "
            "structure. Be strict but practical. Return JSON only.\n\n"
            f"Mode: {mode}\n"
            f"User query:\n{state.user_query}\n\n"
            f"Learnings:\n{learnings}\n\n"
            f"Sources:\n{sources}\n\n"
            f"Draft:\n{output}\n\n"
            "JSON shape: {\"score\": 0.0-1.0, \"passed\": boolean, "
            "\"issues\": [{\"type\": string, \"severity\": \"low|medium|high\", "
            "\"claim\": string, \"problem\": string, \"suggestedFix\": string}]}"
        )
        data = await self._generate_json_dict(prompt)
        try:
            return RedReview.model_validate(data)
        except ValidationError:
            return RedReview.model_validate(parse_json_object(""))

    async def _blue_revise(
        self,
        state: ResearchState,
        output: str,
        review: RedReview,
        *,
        mode: str,
    ) -> str:
        issue_lines = "\n".join(
            f"- [{issue.severity}] {issue.type}: {issue.problem} Fix: {issue.suggested_fix}"
            for issue in review.issues
        )
        prompt = (
            "You are the Blue Agent in a Red-Blue research quality system. Revise the draft using "
            "only the provided learnings and sources. Apply ADD, DELETE, MODIFY, or VERIFY fixes. "
            "Remove or soften unsupported claims instead of inventing facts. Return JSON only.\n\n"
            f"Mode: {mode}\n"
            f"User query:\n{state.user_query}\n\n"
            f"Issues:\n{issue_lines}\n\n"
            f"Learnings:\n{chr(10).join('- ' + item for item in state.learnings[:30])}\n\n"
            f"Sources:\n{chr(10).join('- ' + url for url in state.visited_urls[:30])}\n\n"
            f"Draft:\n{output}\n\n"
            "JSON shape: {\"actions\": [{\"op\":\"ADD|DELETE|MODIFY|VERIFY\", "
            "\"target\": string, \"reason\": string, \"replacement\": string}], "
            "\"revisedReport\": string}"
        )
        data = await self._generate_json_dict(prompt)
        try:
            revision = BlueRevision.model_validate(data)
            return revision.revised_report
        except ValidationError:
            logger.warning("Blue Agent returned invalid revision JSON; keeping previous draft.")
            return output

    async def _generate_json_dict(self, prompt: str) -> dict:
        client: AsyncOpenAI = self.llm.client
        response = await client.chat.completions.create(
            model=self.llm.settings.model,
            messages=[
                {"role": "system", "content": system_prompt()},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        return parse_json_object(content)


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
