import logging
from typing import Self

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel

from livingbot import llm_config
from livingbot.prompts import CHIME_IN_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class ChimeInDecision(BaseModel):
    chime_in: bool
    reason: str = Field(default="", max_length=200)


class ChimeInJudge:
    @classmethod
    def create(cls) -> Self:
        return cls(
            llm_config.build_chat_model(
                llm_config.CHIME_IN_MODEL, reasoning_effort="low"
            )
        )

    def __init__(self, model: OpenAIChatModel) -> None:
        self._agent: Agent[None, ChimeInDecision] = Agent(
            model,
            name="chime_in",
            instructions=CHIME_IN_SYSTEM_PROMPT,
            output_type=ChimeInDecision,
        )

    async def decide(self, history: list[str]) -> ChimeInDecision | None:
        try:
            result = await self._agent.run("\n".join(history))
        except Exception:
            logger.exception("Chime-in judgement failed")
            return None
        return result.output
