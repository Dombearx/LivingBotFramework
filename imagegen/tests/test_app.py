import base64
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from imagegen.app import app

client = TestClient(app)


@patch.dict("os.environ", {"OPENROUTER_API_KEY": "key"})
@patch(
    "imagegen.app.openrouter.generate",
    new_callable=AsyncMock,
    return_value=(b"image-bytes", 0.02),
)
def test_generate_sends_prompt_and_seed_without_references(
    mock_generate: AsyncMock,
) -> None:
    client.post("/generate", json={"prompt": "a quiet park", "seed": 7})

    mock_generate.assert_called_once_with("key", "a quiet park", seed=7)


@patch.dict("os.environ", {"OPENROUTER_API_KEY": "key"})
@patch(
    "imagegen.app.openrouter.generate",
    new_callable=AsyncMock,
    return_value=(b"image-bytes", 0.02),
)
def test_generate_without_seed_asks_for_a_random_one(
    mock_generate: AsyncMock,
) -> None:
    client.post("/generate", json={"prompt": "a quiet park"})

    assert mock_generate.call_args.kwargs["seed"] is None


@patch.dict("os.environ", {"OPENROUTER_API_KEY": "key"})
@patch(
    "imagegen.app.openrouter.generate",
    new_callable=AsyncMock,
    return_value=(b"image-bytes", 0.02),
)
def test_generate_with_reference_forwards_the_reference_images(
    mock_generate: AsyncMock,
) -> None:
    client.post(
        "/generate-with-reference",
        json={"prompt": "at the gym", "reference_images": ["data:image/png;base64,AA"]},
    )

    mock_generate.assert_called_once_with(
        "key", "at the gym", reference_images=["data:image/png;base64,AA"]
    )


@patch.dict("os.environ", {"OPENROUTER_API_KEY": "key"})
@patch(
    "imagegen.app.openrouter.generate",
    new_callable=AsyncMock,
    return_value=(b"image-bytes", 0.02),
)
def test_generate_returns_base64_encoded_image_and_cost(
    mock_generate: AsyncMock,
) -> None:
    response = client.post("/generate", json={"prompt": "a quiet park"})

    assert response.json() == {
        "image_base64": base64.b64encode(b"image-bytes").decode(),
        "cost": 0.02,
    }


def test_generate_with_reference_rejects_empty_reference_image_list() -> None:
    response = client.post(
        "/generate-with-reference",
        json={"prompt": "at the gym", "reference_images": []},
    )

    assert response.status_code == 422
