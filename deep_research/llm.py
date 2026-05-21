from __future__ import annotations

import asyncio
import json
import logging
from typing import TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from .config import get_settings
from .json_repair import JSONRepairError, validate_json_model
from .prompts import system_prompt

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)


class LLM:
    def __init__(self) -> None:
        self.settings = get_settings()
        if not self.settings.openai_api_key:
            raise RuntimeError(
                "Set DEEPSEEK_API_KEY, OPENAI_API_KEY, or OPENAI_KEY before running deep research."
            )
        self.client = AsyncOpenAI(
            api_key=self.settings.openai_api_key,
            base_url=self.settings.openai_base_url,
        )

    async def generate_json(self, prompt: str, schema: type[T]) -> T:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        messages = _json_messages(prompt, schema_json)
        last_content = ""
        last_error: Exception | None = None

        for attempt in range(3):
            try:
                response = await self.client.chat.completions.create(
                    model=self.settings.model,
                    messages=messages,
                    response_format={"type": "json_object"},
                )
                last_content = response.choices[0].message.content or "{}"
                return validate_json_model(last_content, schema)
            except (JSONRepairError, ValidationError) as exc:
                last_error = exc
                _log_retry(schema, attempt, exc, reason="Invalid JSON")
                if attempt >= 2:
                    break
                messages.extend(_repair_messages(schema, last_content, exc))
            except Exception as exc:
                last_error = exc
                if attempt >= 2:
                    break
                _log_retry(schema, attempt, exc, reason="LLM JSON call failed")
            await asyncio.sleep(0.5 * (attempt + 1))

        raise RuntimeError(
            f"Model returned JSON that did not match {schema.__name__}: {last_content}"
        ) from last_error


def _json_messages(prompt: str, schema_json: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system_prompt()},
        {
            "role": "user",
            "content": (
                f"{prompt}\n\n"
                "Return only valid JSON matching this JSON Schema. Do not include markdown, "
                "comments, or explanatory text:\n"
                f"{schema_json}"
            ),
        },
    ]


def _repair_messages(
    schema: type[BaseModel],
    content: str,
    error: Exception,
) -> list[dict[str, str]]:
    return [
        {"role": "assistant", "content": content or "{}"},
        {
            "role": "user",
            "content": (
                f"The previous response did not validate as {schema.__name__}: {error}\n"
                "Return corrected JSON only, matching the schema exactly."
            ),
        },
    ]


def _log_retry(schema: type[BaseModel], attempt: int, error: Exception, *, reason: str) -> None:
    logger.warning("%s for %s on attempt %s/3: %s", reason, schema.__name__, attempt + 1, error)
