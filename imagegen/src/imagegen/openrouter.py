import base64
import logging
from typing import Any

import httpx
import logfire

logger = logging.getLogger(__name__)

IMAGES_URL = "https://openrouter.ai/api/v1/images"
# One model for both endpoints: it does plain text-to-image and multi-reference
# editing and keeps a subject recognisable. About $0.018 per 1K image.
IMAGE_MODEL = "qwen/qwen-image-2.1-turbo"
RESOLUTION = "1K"
REQUEST_TIMEOUT_SECONDS = 300.0


async def generate(
    api_key: str,
    prompt: str,
    reference_images: list[str] | None = None,
    seed: int | None = None,
) -> tuple[bytes, float | None]:
    body: dict[str, Any] = {
        "model": IMAGE_MODEL,
        "prompt": prompt,
        "resolution": RESOLUTION,
    }
    if reference_images:
        body["input_references"] = [
            {"type": "image_url", "image_url": {"url": image}}
            for image in reference_images
        ]
    if seed is not None:
        body["seed"] = seed
    with logfire.span("openrouter_image", model=IMAGE_MODEL) as span:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                IMAGES_URL,
                json=body,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        response.raise_for_status()
        data = response.json()
        image_bytes = base64.b64decode(data["data"][0]["b64_json"])
        cost = data.get("usage", {}).get("cost")
        span.set_attribute("cost", cost)
    logger.info("Image generated (%d bytes), cost=$%s", len(image_bytes), cost)
    return image_bytes, cost
