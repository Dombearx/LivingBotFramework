import random
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from livingbot import config
from livingbot.timeformat import humanize_ago


class Lift(BaseModel):
    name: str
    weight_kg: float
    step_kg: float
    # Progress slows to a crawl as she nears this, so her numbers level off where a
    # strong amateur's would instead of climbing forever.
    ceiling_kg: float


def _starting_lifts() -> list[Lift]:
    return [
        Lift(name="przysiad", weight_kg=100, step_kg=5, ceiling_kg=150),
        Lift(name="wyciskanie leżąc", weight_kg=65, step_kg=2.5, ceiling_kg=90),
        Lift(name="martwy ciąg", weight_kg=125, step_kg=5, ceiling_kg=180),
    ]


class LiftEvent(BaseModel):
    at: datetime
    lift: str
    weight_kg: float
    kind: Literal["pr", "missed"]


class LiftLog(BaseModel):
    lifts: list[Lift] = Field(default_factory=_starting_lifts)
    events: list[LiftEvent] = Field(default_factory=list)
    processed_session_ids: list[str] = Field(default_factory=list)


def pr_chance(lift: Lift) -> float:
    headroom = max(0.0, lift.ceiling_kg - lift.weight_kg) / lift.ceiling_kg
    return config.LIFT_PR_CHANCE * min(1.0, 3.0 * headroom)


def train_session(log: LiftLog, session_id: str, at: datetime) -> LiftLog:
    """One gym session: she pushes one of her lifts, and it goes up, fails or holds."""
    lift = random.choice(log.lifts)
    roll = random.random()
    chance = pr_chance(lift)
    if roll < chance:
        lift.weight_kg += lift.step_kg
        log.events.append(
            LiftEvent(at=at, lift=lift.name, weight_kg=lift.weight_kg, kind="pr")
        )
    elif roll < chance + config.LIFT_MISS_CHANCE:
        log.events.append(
            LiftEvent(
                at=at,
                lift=lift.name,
                weight_kg=lift.weight_kg + lift.step_kg,
                kind="missed",
            )
        )
    log.processed_session_ids.append(session_id)
    log.processed_session_ids = log.processed_session_ids[
        -config.LIFT_PROCESSED_SESSION_LIMIT :
    ]
    cutoff = at - config.LIFT_EVENT_RETENTION
    log.events = [event for event in log.events if event.at >= cutoff]
    return log


def build_lifts_block(log: LiftLog, now: datetime) -> str:
    numbers = ", ".join(f"{lift.name} {lift.weight_kg:g} kg" for lift in log.lifts)
    lines = [
        f"Your current lifting numbers (one-rep max): {numbers}.",
        "Those are the most you have ever lifted. Anything heavier you have not done "
        "yet.",
    ]
    recent = [
        event
        for event in log.events
        if now - event.at < config.LIFT_RECENT_WINDOW and event.at <= now
    ]
    if recent:
        lines.append("Recently at the gym:")
        for event in sorted(recent, key=lambda e: e.at, reverse=True):
            when = humanize_ago(event.at, now)
            if event.kind == "pr":
                lines.append(
                    f"  new PR on {event.lift}: {event.weight_kg:g} kg ({when})"
                )
            else:
                lines.append(
                    f"  failed {event.lift} at {event.weight_kg:g} kg ({when}) "
                    "— still annoyed about it"
                )
    return "\n".join(lines) + "\n\n"


class LiftStore:
    def __init__(self, data_path: Path) -> None:
        self._path = data_path / "lifts.json"
        data_path.mkdir(parents=True, exist_ok=True)

    def load(self) -> LiftLog:
        if not self._path.exists():
            return LiftLog()
        return LiftLog.model_validate_json(self._path.read_text())

    def save(self, log: LiftLog) -> None:
        self._path.write_text(log.model_dump_json(indent=2))
