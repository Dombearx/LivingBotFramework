from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from livingbot import config
from livingbot.timeformat import humanize_ago


class Statement(BaseModel):
    at: datetime
    channel_id: int
    text: str


class StatementLog(BaseModel):
    entries: list[Statement] = Field(default_factory=list)

    def add(self, statement: Statement) -> None:
        cutoff = statement.at - config.STATEMENT_RETENTION
        self.entries = [entry for entry in self.entries if entry.at >= cutoff]
        self.entries.append(statement)

    # Kept to one channel so something she said in a private chat never leaks into
    # what she posts elsewhere.
    def recent_in(self, channel_id: int) -> list[Statement]:
        in_channel = [e for e in self.entries if e.channel_id == channel_id]
        return in_channel[-config.STATEMENT_PROMPT_LIMIT :]


def statement_lines(statements: list[Statement], now: datetime) -> list[str]:
    return [f"  ({humanize_ago(s.at, now)}) {s.text}" for s in statements]


class StatementStore:
    def __init__(self, data_path: Path) -> None:
        self._path = data_path / "statements.json"
        data_path.mkdir(parents=True, exist_ok=True)

    def load(self) -> StatementLog:
        if not self._path.exists():
            return StatementLog()
        return StatementLog.model_validate_json(self._path.read_text())

    def save(self, log: StatementLog) -> None:
        self._path.write_text(log.model_dump_json(indent=2))
