from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import discord

from livingbot.history import current_conversation

START = datetime(2026, 6, 24, 12, 0, tzinfo=timezone.utc)


def message_at(minutes_ago: int) -> MagicMock:
    message = MagicMock(spec=discord.Message)
    message.created_at = START - timedelta(minutes=minutes_ago)
    return message


def test_current_conversation_stops_at_long_pause() -> None:
    messages = [message_at(m) for m in (0, 5, 10, 300, 305)]

    kept = current_conversation(messages, min_messages=2, gap=timedelta(hours=3))

    assert kept == messages[:3]


def test_current_conversation_keeps_minimum_across_pause() -> None:
    messages = [message_at(m) for m in (0, 300, 600, 900)]

    kept = current_conversation(messages, min_messages=3, gap=timedelta(hours=3))

    assert kept == messages[:3]
