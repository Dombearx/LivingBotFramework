from unittest.mock import AsyncMock, MagicMock, patch

from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from livingbot.spice import SpiceClassifier, SpiceVerdict


@patch.object(Agent, "run", new_callable=AsyncMock)
async def test_classify_returns_the_models_verdict(mock_run: AsyncMock) -> None:
    verdict = SpiceVerdict(bold=True, reason="innuendo")
    mock_run.return_value = MagicMock(output=verdict)
    classifier = SpiceClassifier(TestModel())

    result = await classifier.classify(["earlier"], ["podnieca cię siłownia?"])

    assert result == verdict


@patch.object(Agent, "run", new_callable=AsyncMock, side_effect=RuntimeError("boom"))
async def test_classify_returns_none_when_the_model_call_fails(
    mock_run: AsyncMock,
) -> None:
    classifier = SpiceClassifier(TestModel())

    result = await classifier.classify([], ["hej"])

    assert result is None
