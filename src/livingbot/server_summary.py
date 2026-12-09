import logging
from datetime import date
from pathlib import Path
from typing import Self

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel

from livingbot import llm_config
from livingbot.prompts import SERVER_SUMMARY_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class ServerSummary(BaseModel):
    day: date
    text: str


class ServerSummaryStore:
    def __init__(self, data_path: Path) -> None:
        self._path = data_path / "server_summary.json"
        data_path.mkdir(parents=True, exist_ok=True)

    def load(self) -> ServerSummary | None:
        if not self._path.exists():
            return None
        return ServerSummary.model_validate_json(self._path.read_text())

    def save(self, summary: ServerSummary) -> None:
        self._path.write_text(summary.model_dump_json(indent=2))


class ServerSummarizer:
    @classmethod
    def create(cls) -> Self:
        return cls(
            llm_config.build_chat_model(
                llm_config.SERVER_SUMMARY_MODEL, reasoning_effort="low"
            )
        )

    def __init__(self, model: OpenAIChatModel) -> None:
        self._agent: Agent[None, str] = Agent(
            model, name="server_summary", instructions=SERVER_SUMMARY_SYSTEM_PROMPT
        )

    async def summarize(self, digest: list[str]) -> str | None:
        try:
            result = await self._agent.run("\n".join(digest))
        except Exception:
            logger.exception("Failed to summarise the server's recent chats")
            return None
        return result.output.strip()
