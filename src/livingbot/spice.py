import logging
from typing import Self

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel

from livingbot import llm_config
from livingbot.prompts import SPICE_CLASSIFIER_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class SpiceVerdict(BaseModel):
    bold: bool
    reason: str = Field(default="", max_length=200)


class SpiceClassifier:
    @classmethod
    def create(cls) -> Self:
        return cls(
            llm_config.build_chat_model(
                llm_config.SPICE_CLASSIFIER_MODEL, reasoning_effort="low"
            )
        )

    def __init__(self, model: OpenAIChatModel) -> None:
        self._agent: Agent[None, SpiceVerdict] = Agent(
            model,
            name="spice_classifier",
            instructions=SPICE_CLASSIFIER_SYSTEM_PROMPT,
            output_type=SpiceVerdict,
        )

    async def classify(
        self, history: list[str], new_messages: list[str]
    ) -> SpiceVerdict | None:
        prompt = (
            "Conversation so far:\n"
            + "\n".join(history[-8:])
            + "\n\nNew message(s) she is replying to:\n"
            + "\n".join(new_messages)
        )
        try:
            result = await self._agent.run(prompt)
        except Exception:
            # Falling back to the usual model costs her some edge on one reply; failing
            # the reply outright would cost her the reply.
            logger.exception("Spice classification failed")
            return None
        return result.output
