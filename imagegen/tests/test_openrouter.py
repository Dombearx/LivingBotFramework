import base64
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from imagegen import openrouter


def _response(json_data: dict) -> MagicMock:
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = json_data
    return response


def _client(response: MagicMock) -> MagicMock:
    client = MagicMock()
    client.post = AsyncMock(return_value=response)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


IMAGE_RESPONSE = {
    "data": [{"b64_json": base64.b64encode(b"png-bytes").decode()}],
    "usage": {"cost": 0.018},
}


@patch("imagegen.openrouter.httpx.AsyncClient")
async def test_generate_returns_decoded_image_and_reported_cost(
    mock_client_cls: MagicMock,
) -> None:
    mock_client_cls.return_value = _client(_response(IMAGE_RESPONSE))

    result = await openrouter.generate("key", "a park")

    assert result == (b"png-bytes", 0.018)


@patch("imagegen.openrouter.httpx.AsyncClient")
async def test_generate_with_references_sends_them_as_input_references(
    mock_client_cls: MagicMock,
) -> None:
    client = _client(_response(IMAGE_RESPONSE))
    mock_client_cls.return_value = client

    await openrouter.generate("key", "at the gym", reference_images=["data:x"])

    body = client.post.call_args.kwargs["json"]
    assert body["input_references"] == [
        {"type": "image_url", "image_url": {"url": "data:x"}}
    ]


@patch("imagegen.openrouter.httpx.AsyncClient")
async def test_generate_without_references_or_seed_omits_both(
    mock_client_cls: MagicMock,
) -> None:
    client = _client(_response(IMAGE_RESPONSE))
    mock_client_cls.return_value = client

    await openrouter.generate("key", "a park")

    body = client.post.call_args.kwargs["json"]
    assert body == {
        "model": openrouter.IMAGE_MODEL,
        "prompt": "a park",
        "resolution": openrouter.RESOLUTION,
    }


@patch("imagegen.openrouter.httpx.AsyncClient")
async def test_generate_raises_when_openrouter_rejects_the_request(
    mock_client_cls: MagicMock,
) -> None:
    response = _response({})
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "400", request=MagicMock(), response=MagicMock()
    )
    mock_client_cls.return_value = _client(response)

    with pytest.raises(httpx.HTTPStatusError):
        await openrouter.generate("key", "a park")
