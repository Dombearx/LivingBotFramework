import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from livingbot import config

CommitmentStatus = Literal["open", "fulfilled", "dropped"]


class Commitment(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    user_id: str
    channel_id: int
    description: str
    due_hint: str
    made_at: datetime
    status: CommitmentStatus = "open"
    # When she last brought this up on her own. Bringing it up is not keeping it: an
    # open promise comes back after a cooldown, and only resolve_commitment (or
    # retirement) ends it.
    nudged_at: datetime | None = None
    # When the follow-up judge decides it is not time yet, it also estimates how
    # long the wait still is; until this moment passes the promise is skipped
    # without spending a judgement call on it.
    check_after: datetime | None = None
    # Whether it hangs on something happening first rather than on a time or place.
    awaits_event: bool = False

    def is_due(self, now: datetime) -> bool:
        if self.check_after is not None:
            return self.check_after <= now
        return (
            self.nudged_at is None
            or self.nudged_at + config.COMMITMENT_FOLLOWUP_COOLDOWN <= now
        )

    def is_stale(self, now: datetime) -> bool:
        shelf_life = (
            config.COMMITMENT_AWAITING_EVENT_RETIREMENT_PERIOD
            if self.awaits_event
            else config.COMMITMENT_RETIREMENT_PERIOD
        )
        return self.made_at < now - shelf_life


class Commitments(BaseModel):
    entries: list[Commitment] = Field(default_factory=list)

    def open_entries(self) -> list[Commitment]:
        return [c for c in self.entries if c.status == "open"]

    def awaiting_followup(self, now: datetime) -> list[Commitment]:
        return [c for c in self.open_entries() if c.is_due(now)]

    def wake_open(self, now: datetime) -> None:
        for commitment in self.open_entries():
            commitment.check_after = now


class CommitmentStore:
    def __init__(self, data_path: Path) -> None:
        self._path = data_path / "commitments.json"
        data_path.mkdir(parents=True, exist_ok=True)

    def load(self) -> Commitments:
        if not self._path.exists():
            return Commitments()
        return Commitments.model_validate_json(self._path.read_text())

    def save(self, commitments: Commitments) -> None:
        self._path.write_text(commitments.model_dump_json(indent=2))
