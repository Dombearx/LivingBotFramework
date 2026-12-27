from datetime import timedelta
from pathlib import Path

MEMORY_DATA_PATH = Path("data/memories")
MOOD_DATA_PATH = Path("data/mood")
RELATION_DATA_PATH = Path("data/relations")
CALENDAR_DATA_PATH = Path("data/calendar")
ACTIVITY_NOTES_DATA_PATH = Path("data/activity_notes")
INVENTORY_DATA_PATH = Path("data/inventory")
SPENDING_DATA_PATH = Path("data/spending")
HOBBY_DATA_PATH = Path("data/hobbies")
PREFERENCE_DATA_PATH = Path("data/preferences")
HOBBY_COOLDOWN = timedelta(days=14)
RECENT_HOBBY_WINDOW = timedelta(days=14)
RECENT_PURCHASE_WINDOW = timedelta(days=7)
STORY_DATA_PATH = Path("data/stories")
STORY_IMAGE_PATH = Path("data/story_images")
# Reference photos of Mugda passed to the image-editing model so generated
# selfies keep the same face and body build.
MUGDA_REFERENCE_IMAGE_PATHS = [
    Path("images/reference/mugda_kowal.jpeg"),
    Path("images/reference/mugda_łąka.jpeg"),
    Path("images/reference/mugda_kwiaty.jpeg"),
]
SPONTANEOUS_DATA_PATH = Path("data/spontaneous")
SCHEDULED_POST_DATA_PATH = Path("data/scheduled_posts")
COMMITMENT_DATA_PATH = Path("data/commitments")
# How long an unkept promise stays worth chasing. Past this she quietly lets it
# go, the way people do, instead of carrying it around forever.
COMMITMENT_RETIREMENT_PERIOD = timedelta(days=14)
# A promise tied to something happening first ("once I hit 70") has no date to run
# past, so it gets far longer before she lets it go.
COMMITMENT_AWAITING_EVENT_RETIREMENT_PERIOD = timedelta(days=90)
# How long she leaves a promise alone after bringing it up without keeping it.
COMMITMENT_FOLLOWUP_COOLDOWN = timedelta(days=4)
# How long before retrying a follow-up whose message wasn't fit to send.
COMMITMENT_WITHHELD_RETRY_HOURS = 24.0
# Fallback wait when the follow-up judge doesn't estimate one itself.
COMMITMENT_DEFAULT_RETRY_HOURS = 3.0
# How much of the channel the follow-up judge sees, so it can tell whether she
# already followed through or the moment has passed.
COMMITMENT_FOLLOWUP_HISTORY_LIMIT = 15
PHOTO_COOLDOWN_DATA_PATH = Path("data/photo_cooldown")
IGNORE_DATA_PATH = Path("data/ignores")
# How much she has to dislike someone before blanking them is even an option.
# Lines up with the "they rub you the wrong way" band in relations.py, so a mild
# reservation about someone never buys silence.
IGNORE_ATTITUDE_THRESHOLD = -20.0
# The next message from someone she ignored always gets through. Without this a
# low attitude would spiral into permanent silence with no way back for them.
IGNORE_COOLDOWN = timedelta(hours=12)
HOME_LOCATION = "home"
DEFAULT_HOBBIES = ["gym"]
# The life loop wakes on a jittered interval rather than exactly on the hour, so
# her unprompted messages don't land in a visibly mechanical rhythm.
LIFE_LOOP_INTERVAL_MIN_SECONDS = 3000
LIFE_LOOP_INTERVAL_MAX_SECONDS = 4200
PHOTO_COOLDOWN_MIN = 10
PHOTO_COOLDOWN_MAX = 20
STORY_TIED_TO_PLAN_PROBABILITY = 0.3
# The hours she is awake and active; outside this window she is asleep.
AWAKE_HOUR_START = 8
AWAKE_HOUR_END = 23
# Spread over which she gets to messages that waited overnight, so the backlog
# isn't answered the second AWAKE_HOUR_START ticks over.
WAKE_UP_JITTER_MINUTES = 45.0
STORY_AVOID_RECENT_LIMIT = 20
# How many prior channel messages are fetched as context each time she responds.
# She keeps them back to the last long pause (CONVERSATION_GAP), so she sees the
# conversation she is answering rather than a fixed slice of the channel, but always
# at least CHANNEL_HISTORY_MIN so a reply after a quiet spell isn't context-free.
CHANNEL_HISTORY_LIMIT = 40
CHANNEL_HISTORY_MIN = 8
CONVERSATION_GAP = timedelta(hours=3)
# Other bots post long reports; in her history they are cut to this so they don't
# crowd out what people actually said.
HISTORY_BOT_MESSAGE_MAX_LENGTH = 300
# Most earlier messages load_context may read for a single reply, across all its
# calls, so a confused model can't page back through the whole channel.
LOAD_CONTEXT_BUDGET = 150
# How many images from those prior messages are re-attached for her to look at
# again. Every one of them is re-uploaded to the model on each reply, so this
# stays small — only the most recent pictures are worth seeing twice.
HISTORY_IMAGE_LIMIT = 4
# How many images to pull off the messages someone replied to. Separate from the
# history budget above: a reply to a picture is a direct request to look at it, so
# it is worth attaching even when the picture is too old to still be in history.
REPLY_IMAGE_LIMIT = 4
# How many of her own recent messages the reply-shape labeller reads when deciding
# whether they have all started ending the same way.
RECENT_OWN_MESSAGE_LIMIT = 4
# How many messages she sends between reminders of the server's custom emoji.
# Listing them every time would push her into using them constantly.
SERVER_EMOJI_REMINDER_INTERVAL = 10
# Channel she drops the occasional unprompted message into. Set this to the
# hardcoded channel's ID; while it is None she never posts on her own.
RANDOM_POST_CHANNEL_ID: int | None = 1184946204333850694
RANDOM_POST_MIN_DAYS = 2.0
RANDOM_POST_MAX_DAYS = 4.0
# How long a message must have sat unanswered before she is told why she is only
# getting to it now. Below this, a reply is prompt enough to need no explanation.
DELAY_EXPLANATION_THRESHOLD = timedelta(minutes=20)
ONBOARDING_PERIOD = timedelta(days=3)
ONBOARDING_RESPONSE_BOOST = 2.0
ONBOARDING_REST_DELAY_DIVISOR = 4.0
STATEMENT_DATA_PATH = Path("data/statements")
STATEMENT_RETENTION = timedelta(days=14)
# How many of her own past messages in a channel she is reminded of.
STATEMENT_PROMPT_LIMIT = 15
# How much of the conversation the consistency checker reads around her draft.
CONSISTENCY_HISTORY_LIMIT = 15
LIFT_DATA_PATH = Path("data/lifts")
# The hobby whose finished calendar sessions move her lifting numbers.
LIFT_HOBBY = "gym"
# Chance a session sets a PR while she is far from her ceiling; it shrinks as she
# closes in on it.
LIFT_PR_CHANCE = 0.3
LIFT_MISS_CHANCE = 0.15
LIFT_RECENT_WINDOW = timedelta(days=14)
LIFT_EVENT_RETENTION = timedelta(days=30)
# Finished sessions are remembered by id so a session is never trained twice. The
# calendar keeps a week of past entries, so this only needs to outlast that.
LIFT_PROCESSED_SESSION_LIMIT = 50
# Channels she reads to know what the group has been up to before posting on her
# own. Reading only: she still only ever posts unprompted in RANDOM_POST_CHANNEL_ID.
SERVER_DIGEST_CHANNEL_IDS: list[int] = [799677088609075212, 1184946204333850694]
SERVER_DIGEST_WINDOW = timedelta(hours=48)
SERVER_DIGEST_LIMIT_PER_CHANNEL = 60
# Long posts (the other bots' daily summaries) are cut so the digest stays a skim.
SERVER_DIGEST_MAX_LINE_LENGTH = 300
# Butting into conversations in the bot channel that weren't aimed at her.
CHIME_IN_COOLDOWN = timedelta(minutes=45)
CHIME_IN_HISTORY_LIMIT = 12
# A reply split on blank lines goes out as at most this many Discord messages.
MAX_MESSAGES_PER_REPLY = 3
MESSAGE_GAP_SECONDS_MIN = 0.8
MESSAGE_GAP_SECONDS_MAX = 2.0
# Share of edgy replies handed to the bold model. The dice are rolled before the spice
# classifier, so the other replies don't pay for classifying at all.
BOLD_MODEL_CHANCE = 0.1
# The once-a-day recap of what the group has been up to. It is written lazily, the
# first time she is about to say something on a given day, so quiet days cost nothing.
SERVER_SUMMARY_DATA_PATH = Path("data/server_summary")
SERVER_SUMMARY_WINDOW = timedelta(days=3)
SERVER_SUMMARY_LIMIT_PER_CHANNEL = 150
