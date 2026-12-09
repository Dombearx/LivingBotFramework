from unittest.mock import AsyncMock, MagicMock, patch

from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from livingbot.chime_in import ChimeInDecision, ChimeInJudge


@patch.object(Agent, "run", new_callable=AsyncMock)
async def test_decide_returns_the_models_decision(mock_run: AsyncMock) -> None:
    decision = ChimeInDecision(chime_in=True, reason="someone bragging")
    mock_run.return_value = MagicMock(output=decision)
    judge = ChimeInJudge(TestModel())

    result = await judge.decide(["Jack: wycisnąłem 60"])

    assert result == decision


@patch.object(Agent, "run", new_callable=AsyncMock, side_effect=RuntimeError("boom"))
async def test_decide_returns_none_when_the_model_call_fails(
    mock_run: AsyncMock,
) -> None:
    judge = ChimeInJudge(TestModel())

    result = await judge.decide(["Jack: hej"])

    assert result is None
