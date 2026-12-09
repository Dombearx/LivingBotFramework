import re

from livingbot import config

_SPACED_DASH = re.compile(r"\s+[—–]\s+")
_MESSAGE_BREAK = re.compile(r"\n\s*\n")


def strip_long_dashes(text: str) -> str:
    """Em and en dashes are the surest tell of model-written text in a chat."""
    text = _SPACED_DASH.sub(", ", text)
    return text.replace("—", "-").replace("–", "-")


def split_into_messages(text: str) -> list[str]:
    parts = [part.strip() for part in _MESSAGE_BREAK.split(text) if part.strip()]
    if len(parts) <= config.MAX_MESSAGES_PER_REPLY:
        return parts
    keep = config.MAX_MESSAGES_PER_REPLY - 1
    return parts[:keep] + ["\n".join(parts[keep:])]
