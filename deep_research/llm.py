from __future__ import annotations

import json
from typing import TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from .config import get_settings
from .prompts import system_prompt

T = TypeVar("T", bound=BaseModel)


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
        response = await self.client.chat.completions.create(
            model=self.settings.model,
            messages=[
                {"role": "system", "content": system_prompt()},
                {
                    "role": "user",
                    "content": (
                        f"{prompt}\n\n"
                        "Return only valid JSON matching this JSON Schema:\n"
                        f"{schema_json}"
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content or "{}"
        try:
            return schema.model_validate_json(content)
        except ValidationError as exc:
            raise RuntimeError(f"Model returned JSON that did not match {schema.__name__}: {content}") from exc
