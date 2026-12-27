from datetime import datetime, timedelta

from livingbot import config
from livingbot.statements import Statement, StatementLog

NOW = datetime(2026, 6, 24, 15, 0)


def test_recent_in_leaves_out_what_she_said_in_other_channels() -> None:
    here = Statement(at=NOW, channel_id=1, text="tu")
    elsewhere = Statement(at=NOW, channel_id=2, text="gdzie indziej")
    log = StatementLog(entries=[here, elsewhere])

    result = log.recent_in(1)

    assert result == [here]


def test_add_drops_statements_past_their_retention() -> None:
    old = Statement(
        at=NOW - config.STATEMENT_RETENTION - timedelta(days=1), channel_id=1, text="a"
    )
    new = Statement(at=NOW, channel_id=1, text="b")
    log = StatementLog(entries=[old])

    log.add(new)

    assert log.entries == [new]
