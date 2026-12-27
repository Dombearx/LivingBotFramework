import logging
from typing import Self

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel

from livingbot import llm_config
from livingbot.prompts import CONSISTENCY_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class ConsistencyVerdict(BaseModel):
    contradicts: bool
    reason: str = Field(default="", max_length=400)


class ConsistencyChecker:
    @classmethod
    def create(cls) -> Self:
        return cls(
            llm_config.build_chat_model(
                llm_config.CONSISTENCY_MODEL, reasoning_effort="low"
            )
        )

    def __init__(self, model: OpenAIChatModel) -> None:
        self._agent: Agent[None, ConsistencyVerdict] = Agent(
            model,
            name="consistency",
            instructions=CONSISTENCY_SYSTEM_PROMPT,
            output_type=ConsistencyVerdict,
        )

    async def find_contradiction(self, draft: str, context: str) -> str | None:
        """What the draft gets wrong, or None when it can go out as it is."""
        try:
            result = await self._agent.run(
                f"{context}\n\nThe message she is about to send:\n{draft}"
            )
        except Exception:
            # A missed check costs at worst one slip; failing here would cost the
            # message itself.
            logger.exception("Consistency check failed")
            return None
        return result.output.reason if result.output.contradicts else None
