from unittest.mock import AsyncMock, MagicMock, patch

from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from livingbot.consistency import ConsistencyChecker, ConsistencyVerdict


@patch.object(Agent, "run", new_callable=AsyncMock)
async def test_find_contradiction_returns_the_reason(mock_run: AsyncMock) -> None:
    mock_run.return_value = MagicMock(
        output=ConsistencyVerdict(contradicts=True, reason="her best is 67.5")
    )

    result = await ConsistencyChecker(TestModel()).find_contradiction("70!", "facts")

    assert result == "her best is 67.5"


@patch.object(Agent, "run", new_callable=AsyncMock, side_effect=RuntimeError("boom"))
async def test_find_contradiction_when_the_check_fails_lets_the_message_through(
    mock_run: AsyncMock,
) -> None:
    result = await ConsistencyChecker(TestModel()).find_contradiction("70!", "facts")

    assert result is None
