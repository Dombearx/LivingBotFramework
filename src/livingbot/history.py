from datetime import timedelta

import discord


def current_conversation(
    newest_first: list[discord.Message], min_messages: int, gap: timedelta
) -> list[discord.Message]:
    """The messages back to the last pause longer than gap, newest first.

    Always keeps at least min_messages, so someone picking a quiet channel back up
    still gives her something to go on.
    """
    kept: list[discord.Message] = []
    for message in newest_first:
        if len(kept) >= min_messages and kept[-1].created_at - message.created_at > gap:
            break
        kept.append(message)
    return kept
