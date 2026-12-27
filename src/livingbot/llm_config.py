import os

from openai.types.shared import ReasoningEffort
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.openai import OpenAIProvider

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

CHAT_MODEL = "openai/gpt-6.1-terra"
WEEK_PLANNER_MODEL = "openai/gpt-5-nano"
# Her stories are prose the chat agent later retells almost verbatim, so they get the
# same model as her own voice.
STORY_GENERATOR_MODEL = "openai/gpt-6.1-terra"
# Occasionally takes over from CHAT_MODEL for replies the spice classifier flags as
# edgy: innuendo, roasts, questions about her body. It is bolder than she should be
# all the time, so it only gets a small share of those (config.BOLD_MODEL_CHANCE).
BOLD_CHAT_MODEL = "x-ai/grok-4.7"
# Decides whether a reply is edgy enough for BOLD_CHAT_MODEL, so it is cheap.
SPICE_CLASSIFIER_MODEL = "openai/gpt-6-luna"
# Reads every human message in the bot channel that wasn't aimed at her, so cheap.
CHIME_IN_MODEL = "openai/gpt-6-luna"
# Writes the once-a-day recap of the group's chats; reads a few days of messages.
SERVER_SUMMARY_MODEL = "openai/gpt-6-luna"
# Runs on every reply, once per participant, and its judgements are fed straight back
# into the chat agent's prompt — the highest-volume side agent, so it stays cheap.
RELATION_UPDATER_MODEL = "openai/gpt-6-luna"
# This judge only weighs her stated timing ("next time I'm at my computer" vs. how
# much time has actually passed) and whether interjecting now would read as natural.
# The check_after mechanism keeps it to a handful of calls per promise.
COMMITMENT_TIMING_MODEL = "openai/gpt-6-luna"
# Reads every message she is about to send against the facts of her life, so cheap.
CONSISTENCY_MODEL = "openai/gpt-6-luna"
PROMPT_ENHANCER_MODEL = "openai/gpt-5-nano"
# Names what her last few messages share at the end, once per reply. It reads four
# short messages and answers with a phrase, so a cheap model covers it.
REPLY_SHAPE_MODEL = "openai/gpt-6-luna"


def _api_key() -> str:
    return os.environ["OPENROUTER_API_KEY"]


def _base_url() -> str:
    return os.environ.get("OPENROUTER_BASE_URL", DEFAULT_BASE_URL)


def build_chat_model(
    model_name: str, reasoning_effort: ReasoningEffort | None = None
) -> OpenAIChatModel:
    settings = (
        OpenAIChatModelSettings(openai_reasoning_effort=reasoning_effort)
        if reasoning_effort is not None
        else None
    )
    return OpenAIChatModel(
        model_name,
        provider=OpenAIProvider(base_url=_base_url(), api_key=_api_key()),
        settings=settings,
    )
