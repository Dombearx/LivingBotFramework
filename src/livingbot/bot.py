import asyncio
import io
import logging
import os
import random
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

import discord
import logfire

from livingbot import clock, config, prompts
from livingbot.activity_notes import ActivityNotesStore
from livingbot.calendar import Calendar, CalendarStore, WeekPlanner
from livingbot.chime_in import ChimeInJudge
from livingbot.commitment_timing import CommitmentTimingJudge
from livingbot.directory import Directory
from livingbot.commitments import Commitment, CommitmentStatus, CommitmentStore
from livingbot.history import current_conversation
from livingbot.hobbies import EXPERIENCE_PER_SESSION, HobbyStore, find_hobby
from livingbot.ignoring import IgnoreStore, may_ignore, record_ignore
from livingbot.inventory import InventoryStore
from livingbot.lifts import LiftLog, LiftStore, train_session
from livingbot.llm import LLMClient, LLMResult, build_life_state, own_messages
from livingbot.reply_shapes import ReplyShapeLabeller
from livingbot.memory import MemoryStore
from livingbot.mood import (
    FATIGUE_MAX,
    MORNING_WINDOW_END,
    MORNING_WINDOW_START,
    MoodStore,
    add_fatigue,
    apply_interaction_delta,
    build_mood_block,
    is_awake,
    refresh_mood,
)
from livingbot.observability import configure_logfire
from livingbot.photo import PhotoCooldown, PhotoCooldownStore
from livingbot.preferences import PreferenceStore
from livingbot.queue import MessageQueue
from livingbot.relations import (
    Relation,
    RelationStore,
    RelationUpdater,
    apply_update,
)
from livingbot.server_summary import (
    ServerSummarizer,
    ServerSummary,
    ServerSummaryStore,
)
from livingbot.spending import SpendingStore
from livingbot.image import generate_image
from livingbot.scheduled_posts import ScheduledPostStore
from livingbot.spice import SpiceClassifier
from livingbot.spontaneous import SpontaneousStore
from livingbot.statements import Statement, StatementStore
from livingbot.stories import Story, StoryGenerator, StoryStore
from livingbot.style import split_into_messages, strip_long_dashes
from livingbot.timeformat import humanize_ago
from livingbot.tools import (
    MessageImage,
    format_message,
    message_images,
    recent_message_images,
    reply_target_images,
    resolve_reply,
)

if TYPE_CHECKING:
    from discord.abc import MessageableChannel

logger = logging.getLogger(__name__)

DISCORD_MAX_LENGTH = 2000
# Stands in for her reply when the relation updater judges an exchange she
# answered with silence or a bare reaction, so her attitude still moves.
IGNORED_OUTCOME = "(you didn't answer them at all — you ignored this)"


async def _send_chunked(
    channel: discord.abc.Messageable,
    text: str,
    directory: Directory,
    photo: bytes | None = None,
) -> None:
    text = directory.to_mentions(strip_long_dashes(text))
    chunks = [
        part[i : i + DISCORD_MAX_LENGTH]
        for part in split_into_messages(text) or [text]
        for i in range(0, len(part), DISCORD_MAX_LENGTH)
    ]
    for i, chunk in enumerate(chunks):
        if i > 0:
            # Back-to-back messages landing in the same instant read as a bot.
            await asyncio.sleep(
                random.uniform(
                    config.MESSAGE_GAP_SECONDS_MIN, config.MESSAGE_GAP_SECONDS_MAX
                )
            )
        is_last = i == len(chunks) - 1
        if is_last and photo is not None:
            file = discord.File(io.BytesIO(photo), filename="photo.jpg")
            await channel.send(chunk, file=file)
        else:
            await channel.send(chunk)


def _random_datetime_between(start: datetime, end: datetime) -> datetime:
    span = max((end - start).total_seconds(), 0.0)
    return start + timedelta(seconds=random.uniform(0, span))


def _pick_story_slot(
    calendar: Calendar, week_start: date, now: datetime
) -> tuple[datetime, str | None]:
    week_end = datetime.combine(week_start, time()) + timedelta(days=7)
    upcoming = [entry for entry in calendar.entries if entry.end > now]
    if upcoming and random.random() < config.STORY_TIED_TO_PLAN_PROBABILITY:
        entry = random.choice(upcoming)
        occurs_at = _random_datetime_between(max(entry.start, now), entry.end)
        return occurs_at, f"{entry.activity} at {entry.location}"
    earliest = max(now, datetime.combine(week_start, time()))
    return _random_free_moment(earliest, week_end, calendar), None


def _random_free_moment(
    earliest: datetime, week_end: datetime, calendar: Calendar
) -> datetime:
    for _ in range(10):
        day = _random_datetime_between(earliest, week_end)
        moment = day.replace(
            hour=random.randint(config.AWAKE_HOUR_START, config.AWAKE_HOUR_END - 1),
            minute=random.randint(0, 59),
            second=0,
            microsecond=0,
        )
        if earliest <= moment <= week_end and calendar.current_entry(moment) is None:
            return moment
    return _random_datetime_between(earliest, week_end)


def _minutes_until_awake(now: datetime) -> float:
    wake_up = now.replace(
        hour=config.AWAKE_HOUR_START, minute=0, second=0, microsecond=0
    )
    if now >= wake_up:
        wake_up += timedelta(days=1)
    return (wake_up - now).total_seconds() / 60.0


def _next_spontaneous_time(now: datetime) -> datetime:
    days_ahead = random.uniform(
        config.RANDOM_POST_MIN_DAYS, config.RANDOM_POST_MAX_DAYS
    )
    target = now + timedelta(days=days_ahead)
    return target.replace(
        hour=random.randint(config.AWAKE_HOUR_START, config.AWAKE_HOUR_END - 1),
        minute=random.randint(0, 59),
        second=0,
        microsecond=0,
    )


class LivingBot(discord.Client):
    def __init__(
        self,
        llm_client: LLMClient,
        memory_store: MemoryStore,
        relation_store: RelationStore,
        relation_updater: RelationUpdater,
        calendar_store: CalendarStore,
        activity_notes_store: ActivityNotesStore,
        week_planner: WeekPlanner,
        inventory_store: InventoryStore,
        spending_store: SpendingStore,
        hobby_store: HobbyStore,
        story_store: StoryStore,
        story_generator: StoryGenerator,
        mood_store: MoodStore,
        preference_store: PreferenceStore,
        photo_cooldown_store: PhotoCooldownStore,
        ignore_store: IgnoreStore,
        commitment_store: CommitmentStore,
        commitment_timing_judge: CommitmentTimingJudge,
        reply_shape_labeller: ReplyShapeLabeller,
        spontaneous_store: SpontaneousStore | None = None,
        scheduled_post_store: ScheduledPostStore | None = None,
        lift_store: LiftStore | None = None,
        spice_classifier: SpiceClassifier | None = None,
        chime_in_judge: ChimeInJudge | None = None,
        server_summary_store: ServerSummaryStore | None = None,
        server_summarizer: ServerSummarizer | None = None,
        statement_store: StatementStore | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._queue = MessageQueue()
        self._resting: bool = False
        self._next_attempt_at: datetime | None = None
        # Starts spent so the first message she sends carries the emoji list.
        self._messages_since_emoji_reminder = config.SERVER_EMOJI_REMINDER_INTERVAL
        self._response_lock = asyncio.Lock()
        self._state_lock = asyncio.Lock()
        self._llm_client = llm_client
        self._memory_store = memory_store
        self._relation_store = relation_store
        self._relation_updater = relation_updater
        self._calendar_store = calendar_store
        self._activity_notes_store = activity_notes_store
        self._week_planner = week_planner
        self._inventory_store = inventory_store
        self._spending_store = spending_store
        self._hobby_store = hobby_store
        self._story_store = story_store
        self._story_generator = story_generator
        self._mood_store = mood_store
        self._preference_store = preference_store
        self._photo_cooldown_store = photo_cooldown_store
        self._ignore_store = ignore_store
        self._commitment_store = commitment_store
        self._commitment_timing_judge = commitment_timing_judge
        self._reply_shape_labeller = reply_shape_labeller
        self._spontaneous_store = spontaneous_store
        self._scheduled_post_store = scheduled_post_store
        self._lift_store = lift_store
        self._spice_classifier = spice_classifier
        self._chime_in_judge = chime_in_judge
        self._last_chime_in_at: datetime | None = None
        self._server_summary_store = server_summary_store
        self._server_summarizer = server_summarizer
        self._statement_store = statement_store
        # Separate from _state_lock: writing the summary waits on the LLM, and nothing
        # else should stall behind that.
        self._server_summary_lock = asyncio.Lock()

    @property
    def memory_store(self) -> MemoryStore:
        return self._memory_store

    @property
    def relation_store(self) -> RelationStore:
        return self._relation_store

    @property
    def calendar_store(self) -> CalendarStore:
        return self._calendar_store

    @property
    def activity_notes_store(self) -> ActivityNotesStore:
        return self._activity_notes_store

    @property
    def inventory_store(self) -> InventoryStore:
        return self._inventory_store

    @property
    def spending_store(self) -> SpendingStore:
        return self._spending_store

    @property
    def hobby_store(self) -> HobbyStore:
        return self._hobby_store

    @property
    def story_store(self) -> StoryStore:
        return self._story_store

    @property
    def mood_store(self) -> MoodStore:
        return self._mood_store

    @property
    def preference_store(self) -> PreferenceStore:
        return self._preference_store

    @property
    def commitment_store(self) -> CommitmentStore:
        return self._commitment_store

    @property
    def spontaneous_store(self) -> SpontaneousStore | None:
        return self._spontaneous_store

    @property
    def scheduled_post_store(self) -> ScheduledPostStore | None:
        return self._scheduled_post_store

    @property
    def fatigue(self) -> float:
        return self._mood_store.load().fatigue

    @property
    def resting(self) -> bool:
        return self._resting

    @property
    def pending_messages(self) -> list[discord.Message]:
        return self._queue.pending()

    @property
    def next_attempt_at(self) -> datetime | None:
        return self._next_attempt_at

    @property
    def messages_since_photo(self) -> int:
        return self._photo_cooldown_store.load().messages_since_photo

    @property
    def photo_cooldown(self) -> int:
        return self._photo_cooldown_store.load().cooldown

    async def setup_hook(self) -> None:
        self.loop.create_task(self._life_loop())

    async def _life_loop(self) -> None:
        while True:
            try:
                with logfire.span("life_loop_iteration"):
                    await self._ensure_week_planned()
                    await self._progress_lifts()
                    await self._ensure_morning_mood_refresh()
                    await self._story_store.prune_stale(clock.now())
                    await self._maybe_post_spontaneously()
                    await self._maybe_post_scheduled()
                    await self._maybe_follow_up_on_commitments()
            except Exception:
                logger.exception("Life loop iteration failed")
            await asyncio.sleep(
                random.uniform(
                    config.LIFE_LOOP_INTERVAL_MIN_SECONDS,
                    config.LIFE_LOOP_INTERVAL_MAX_SECONDS,
                )
            )

    async def _ensure_morning_mood_refresh(self) -> None:
        now = clock.now()
        if not (MORNING_WINDOW_START <= now.hour < MORNING_WINDOW_END):
            return
        async with self._state_lock:
            mood = self._mood_store.load()
            if mood.last_sleep_date is not None and mood.last_sleep_date >= now.date():
                return
            calendar = self._calendar_store.load()
            mood = refresh_mood(mood, now, calendar)
            self._mood_store.save(mood)
        logger.info("Morning mood refresh: %.1f", mood.value)

    async def _maybe_post_spontaneously(self) -> None:
        if config.RANDOM_POST_CHANNEL_ID is None:
            return
        if self._spontaneous_store is None:
            return
        now = clock.now()
        async with self._state_lock:
            state = self._spontaneous_store.load()
            if state.next_post_at is None:
                state.next_post_at = _next_spontaneous_time(now)
                self._spontaneous_store.save(state)
                return
            if now < state.next_post_at or not is_awake(now):
                return
            state.next_post_at = _next_spontaneous_time(now)
            self._spontaneous_store.save(state)
        channel = self.get_channel(config.RANDOM_POST_CHANNEL_ID)
        if not isinstance(channel, discord.abc.Messageable):
            logger.warning(
                "Spontaneous post channel %s not available",
                config.RANDOM_POST_CHANNEL_ID,
            )
            return
        # The main chat agent writes this too, rather than a separate composer: it is
        # the same person talking to the same people, and only it can reach for
        # take_photo or mark a story told as it tells one.
        directory = self._directory()
        server_digest = await self._server_digest(now)
        result = await self._compose(
            [],
            channel,
            config.RANDOM_POST_CHANNEL_ID,
            now,
            relations=self._relation_store.all(),
            mood=self._mood_store.load(),
            trigger=prompts.build_spontaneous_trigger(server_digest),
            directory=directory,
        )
        if not result.output:
            return
        await self._say(channel, config.RANDOM_POST_CHANNEL_ID, result, directory)
        logger.info("Posted a spontaneous message to channel %s", channel.id)

    async def _compose(
        self,
        user_messages: list[str],
        channel: discord.abc.Messageable,
        channel_id: int,
        now: datetime,
        *args: Any,
        **situation: Any,
    ) -> LLMResult:
        """Have her write something. Every message goes through here, whatever set it
        off, so no path can end up knowing less about her own life than the others."""
        return await self._llm_client.complete(
            user_messages,
            channel,
            channel_id,
            self._calendar_store,
            self._activity_notes_store,
            self._inventory_store,
            self._spending_store,
            self._hobby_store,
            self._story_store,
            self._preference_store,
            self._commitment_store,
            now,
            *args,
            server_emojis=self._server_emojis_for_message(channel),
            lifts=self._lifts(),
            server_summary=await self._server_summary(now),
            **situation,
        )

    async def _say(
        self,
        channel: discord.abc.Messageable,
        channel_id: int,
        result: LLMResult,
        directory: Directory,
    ) -> None:
        if result.photo is not None:
            self._on_photo_taken()
        await _send_chunked(channel, result.output, directory, photo=result.photo)
        if self._statement_store is None:
            return
        log = self._statement_store.load()
        log.add(Statement(at=clock.now(), channel_id=channel_id, text=result.output))
        self._statement_store.save(log)

    def _lifts(self) -> LiftLog | None:
        if self._lift_store is None:
            return None
        return self._lift_store.load()

    async def _progress_lifts(self) -> None:
        if self._lift_store is None:
            return
        now = clock.now()
        finished = [
            entry
            for entry in self._calendar_store.load().past(now)
            if entry.hobby == config.LIFT_HOBBY
        ]
        async with self._state_lock:
            log = self._lift_store.load()
            processed = set(log.processed_session_ids)
            fresh = [entry for entry in finished if entry.id not in processed]
            if not fresh:
                return
            session_ends = {entry.end for entry in fresh}
            for entry in sorted(fresh, key=lambda e: e.end):
                log = train_session(log, entry.id, entry.end)
            self._lift_store.save(log)
            if any(e.kind == "pr" and e.at in session_ends for e in log.events):
                # A promise may hang on exactly this number, so she looks at them now
                # instead of whenever their last estimated wait runs out.
                commitments = self._commitment_store.load()
                commitments.wake_open(now)
                self._commitment_store.save(commitments)
        logger.info("Trained %d finished gym session(s)", len(fresh))

    async def _server_summary(self, now: datetime) -> str | None:
        if self._server_summary_store is None or self._server_summarizer is None:
            return None
        async with self._server_summary_lock:
            summary = self._server_summary_store.load()
            if summary is not None and summary.day == now.date():
                return summary.text or None
            digest = await self._server_digest(
                now,
                config.SERVER_SUMMARY_WINDOW,
                config.SERVER_SUMMARY_LIMIT_PER_CHANNEL,
            )
            text = await self._server_summarizer.summarize(digest) if digest else ""
            if text is None:
                return None
            self._server_summary_store.save(ServerSummary(day=now.date(), text=text))
            logger.info("Wrote today's server summary")
            return text or None

    async def _server_digest(
        self,
        now: datetime,
        window: timedelta = config.SERVER_DIGEST_WINDOW,
        limit_per_channel: int = config.SERVER_DIGEST_LIMIT_PER_CHANNEL,
    ) -> list[str]:
        since = now - window
        lines: list[str] = []
        for channel_id in config.SERVER_DIGEST_CHANNEL_IDS:
            channel = self.get_channel(channel_id)
            if not isinstance(channel, discord.TextChannel):
                logger.warning("Digest channel %s not available", channel_id)
                continue
            newest_first = [
                message
                async for message in channel.history(
                    limit=limit_per_channel,
                    after=since.replace(tzinfo=clock.LOCAL_TZ),
                    oldest_first=False,
                )
            ]
            messages = list(reversed(newest_first))
            if not messages:
                continue
            lines.append(f"#{channel.name}:")
            for message in messages:
                line = format_message(message, own=message.author == self.user)
                if len(line) > config.SERVER_DIGEST_MAX_LINE_LENGTH:
                    line = line[: config.SERVER_DIGEST_MAX_LINE_LENGTH].rstrip() + "…"
                lines.append(f"  {line}")
        return lines

    async def _wants_bold_model(
        self, history: list[str], new_messages: list[str]
    ) -> bool:
        if self._spice_classifier is None:
            return False
        if random.random() >= config.BOLD_MODEL_CHANCE:
            return False
        verdict = await self._spice_classifier.classify(history, new_messages)
        if verdict is None:
            return False
        logger.debug("Spice verdict bold=%s: %s", verdict.bold, verdict.reason)
        return verdict.bold

    async def _maybe_chime_in(self, message: discord.Message) -> None:
        if self._chime_in_judge is None:
            return
        if message.channel.id != config.RANDOM_POST_CHANNEL_ID or message.author.bot:
            return
        now = clock.now()
        if not is_awake(now) or self._resting or self._response_lock.locked():
            return
        if (
            self._last_chime_in_at is not None
            and now - self._last_chime_in_at < config.CHIME_IN_COOLDOWN
        ):
            return
        channel = message.channel
        history_messages = [
            m
            async for m in channel.history(
                limit=config.CHIME_IN_HISTORY_LIMIT, before=message
            )
        ]
        history = [
            format_message(m, own=m.author == self.user)
            for m in reversed(history_messages)
        ] + [format_message(message)]
        decision = await self._chime_in_judge.decide(history)
        if decision is None or not decision.chime_in:
            return
        # Claimed before the slow reply below, so a burst of messages arriving while
        # she types can't send her butting in twice.
        self._last_chime_in_at = now
        with logfire.span(
            "chime_in", channel_id=channel.id, reason=decision.reason
        ) as span:
            async with self._state_lock:
                self._mood_store.save(add_fatigue(self._mood_store.load(), 1))
            bold = await self._wants_bold_model(history[:-1], history[-1:])
            span.set_attribute("bold", bold)
            directory = self._directory()
            result = await self._compose(
                [],
                channel,
                channel.id,
                now,
                relations=[self._relation_store.load(str(message.author.id))],
                mood=self._mood_store.load(),
                history=history,
                trigger=prompts.CHIME_IN_TRIGGER_MESSAGE,
                directory=directory,
                bold=bold,
            )
            if not result.output:
                return
            await self._say(channel, channel.id, result, directory)
        logger.info("Chimed in on channel %s: %s", channel.id, decision.reason)

    async def _maybe_post_scheduled(self) -> None:
        if config.RANDOM_POST_CHANNEL_ID is None:
            return
        if self._scheduled_post_store is None:
            return
        now = clock.now()
        async with self._state_lock:
            posts = self._scheduled_post_store.load()
            due = posts.due(now)
            if not due:
                return
            post = due[0]
            post.status = "posted"
            post.posted_at = now
            self._scheduled_post_store.save(posts)
        channel = self.get_channel(config.RANDOM_POST_CHANNEL_ID)
        if not isinstance(channel, discord.abc.Messageable):
            logger.warning(
                "Scheduled post channel %s not available",
                config.RANDOM_POST_CHANNEL_ID,
            )
            return
        # Same reasoning as the spontaneous post above: the main chat agent writes
        # it, since it's the same person talking to the same people.
        directory = self._directory()
        result = await self._compose(
            [],
            channel,
            config.RANDOM_POST_CHANNEL_ID,
            now,
            relations=self._relation_store.all(),
            mood=self._mood_store.load(),
            trigger=prompts.build_scheduled_post_trigger(
                post.topic,
                directory.name_for(post.mention_user_id)
                if post.mention_user_id is not None
                else None,
            ),
            directory=directory,
        )
        if not result.output:
            await self._cancel_scheduled_post(post.id)
            return
        await self._say(channel, config.RANDOM_POST_CHANNEL_ID, result, directory)
        logger.info(
            "Posted scheduled message about '%s' to channel %s", post.topic, channel.id
        )

    async def _cancel_scheduled_post(self, post_id: str) -> None:
        assert self._scheduled_post_store is not None
        async with self._state_lock:
            posts = self._scheduled_post_store.load()
            for post in posts.entries:
                if post.id == post_id:
                    post.status = "cancelled"
                    post.posted_at = None
            self._scheduled_post_store.save(posts)
        logger.warning("Cancelled scheduled post %s: nothing fit to send", post_id)

    async def _maybe_follow_up_on_commitments(self) -> None:
        now = clock.now()
        await self._retire_stale_commitments(now)
        if not is_awake(now):
            return
        # Everything here is a cheap local filter: a promise only costs a
        # judgement call once its own estimated wait has run out. Promises made in
        # any other channel wait for the person to bring them up again: she only
        # ever speaks unprompted in the bot channel, so she doesn't spam the rest.
        waiting = [
            commitment
            for commitment in self._commitment_store.load().awaiting_followup(now)
            if commitment.channel_id == config.RANDOM_POST_CHANNEL_ID
        ]
        for commitment in waiting:
            if await self._maybe_follow_up_on(commitment, now):
                # One unprompted message per waking, however many are due.
                return

    async def _retire_stale_commitments(self, now: datetime) -> None:
        async with self._state_lock:
            commitments = self._commitment_store.load()
            stale = [c for c in commitments.open_entries() if c.is_stale(now)]
            if not stale:
                return
            for commitment in stale:
                commitment.status = "dropped"
            self._commitment_store.save(commitments)
        logger.info("Let go of %d promise(s) too old to still chase", len(stale))

    async def _maybe_follow_up_on(self, commitment: Commitment, now: datetime) -> bool:
        channel = self.get_channel(commitment.channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            logger.warning(
                "Commitment %s channel %s not available",
                commitment.id,
                commitment.channel_id,
            )
            await self._defer_commitment(
                commitment, now, config.COMMITMENT_DEFAULT_RETRY_HOURS
            )
            return False

        history_messages = [
            message
            async for message in channel.history(
                limit=config.COMMITMENT_FOLLOWUP_HISTORY_LIMIT
            )
        ]
        history = [
            format_message(message, own=message.author == self.user)
            for message in reversed(history_messages)
        ]
        life_state = await build_life_state(
            self._calendar_store,
            self._activity_notes_store,
            self._inventory_store,
            self._spending_store,
            self._hobby_store,
            self._preference_store,
            self._commitment_store,
            self._lifts(),
            self._directory(),
            now,
        )
        situation = self._build_commitment_timing_context(commitment, now, history)
        decision = await self._commitment_timing_judge.decide(
            f"The facts of her life:\n{life_state}{situation}"
        )
        if decision is None:
            await self._defer_commitment(
                commitment, now, config.COMMITMENT_DEFAULT_RETRY_HOURS
            )
            return False

        commitment.awaits_event = decision.awaits_event
        if not decision.should_follow_up:
            retry_hours = (
                decision.retry_in_hours
                if decision.retry_in_hours is not None
                else config.COMMITMENT_DEFAULT_RETRY_HOURS
            )
            await self._defer_commitment(commitment, now, retry_hours)
            logger.debug(
                "Holding off on commitment %s for %.1fh: %s",
                commitment.id,
                retry_hours,
                decision.reason,
            )
            return False

        # It's time — hand the whole thing off to the main chat agent, which has the
        # tools (take_photo, resolve_commitment), memory and context to actually follow
        # through, rather than composing the message here.
        mood = self._mood_store.load()
        memories = await self._memory_store.retrieve(
            [(commitment.description, commitment.user_id)]
        )
        relation = self._relation_store.load(commitment.user_id)
        # Downloaded only now that she is definitely following up, so the far more
        # common "not yet" decision above costs nothing.
        images = await recent_message_images(
            history_messages, config.HISTORY_IMAGE_LIMIT
        )
        directory = self._directory()
        result = await self._compose(
            [],
            channel,
            commitment.channel_id,
            now,
            memories,
            [relation],
            mood,
            images=images,
            history=history,
            commitments=[commitment],
            trigger=prompts.COMMITMENT_TRIGGER_MESSAGE,
            directory=directory,
        )
        if not result.output:
            # Nothing reached them, so even a promise she just marked as kept stays open.
            await self._defer_commitment(
                commitment, now, config.COMMITMENT_WITHHELD_RETRY_HOURS
            )
            return False
        await self._say(channel, commitment.channel_id, result, directory)
        # The agent may have already called resolve_commitment itself while handling
        # this; only stamp nudged_at, don't clobber a status it just set to fulfilled.
        current = next(
            (c for c in self._commitment_store.load().entries if c.id == commitment.id),
            commitment,
        )
        await self._save_commitment_outcome(
            commitment, status=current.status, nudged_at=now, check_after=None
        )
        logger.info(
            "Followed up on commitment %s in channel %s", commitment.id, channel.id
        )
        return True

    async def _defer_commitment(
        self, commitment: Commitment, now: datetime, retry_hours: float
    ) -> None:
        await self._save_commitment_outcome(
            commitment,
            status="open",
            nudged_at=commitment.nudged_at,
            check_after=now + timedelta(hours=retry_hours),
        )

    async def _save_commitment_outcome(
        self,
        commitment: Commitment,
        status: CommitmentStatus,
        nudged_at: datetime | None,
        check_after: datetime | None,
    ) -> None:
        async with self._state_lock:
            commitments = self._commitment_store.load()
            for entry in commitments.entries:
                if entry.id == commitment.id:
                    entry.status = status
                    entry.nudged_at = nudged_at
                    entry.check_after = check_after
                    entry.awaits_event = commitment.awaits_event
            self._commitment_store.save(commitments)

    def _build_commitment_timing_context(
        self, commitment: Commitment, now: datetime, history: list[str]
    ) -> str:
        directory = self._directory()
        mood = self._mood_store.load()
        calendar = self._calendar_store.load()
        lines = [f"Right now it is {now:%A, %Y-%m-%d %H:%M}."]
        current = calendar.current_entry(now)
        if current is not None:
            lines.append(
                f"You are at {current.location}, busy with {current.activity} "
                f"until {current.end:%H:%M}."
            )
        else:
            lines.append(f"You are at {calendar.home_location} with nothing scheduled.")
        lines.append("")
        lines.append(build_mood_block(mood, now).rstrip())
        lines.append("")
        lines.append(
            f"Earlier — {humanize_ago(commitment.made_at, now)} — you promised "
            f"{directory.name_for(commitment.user_id)} that you would: "
            f"{commitment.description}."
        )
        lines.append(
            f'At the time, you said this would happen: "{commitment.due_hint}".'
        )
        lines.append("")
        if history:
            lines.append(
                "What has been said in that channel since, so you can judge whether "
                "speaking up now would feel natural or would cut across the moment:"
            )
            lines.extend(f"  {message}" for message in history)
        else:
            lines.append("Nothing has been said in that channel since she promised it.")
        return "\n".join(lines)

    async def _ensure_week_planned(self) -> None:
        now = clock.now()
        calendar = self._calendar_store.load()
        calendar.prune_past(now)
        self._calendar_store.save(calendar)
        week_start = calendar.next_week_to_plan(now)
        if week_start is None:
            return
        entries = await self._week_planner.plan(
            week_start,
            self._hobby_store.load(),
            calendar.home_location,
            now,
        )
        if not entries:
            # Leaving the week unplanned means the next loop iteration retries it;
            # marking it planned would cost her the whole week over one failed call.
            logger.warning(
                "Planner returned no entries for week starting %s", week_start
            )
            return
        # Reload so plans the bot added through tools while we awaited the
        # planner aren't clobbered by this save.
        calendar = self._calendar_store.load()
        calendar.prune_past(now)
        activity_notes = self._activity_notes_store.load()
        for entry in entries:
            activity_notes.apply_to(entry)
        calendar.entries.extend(entries)
        calendar.planned_week_start = week_start
        for entry in entries:
            if entry.hobby:
                self._hobby_store.gain_experience(entry.hobby, EXPERIENCE_PER_SESSION)
        logger.info(
            "Planned week starting %s with %d entries", week_start, len(entries)
        )
        self._calendar_store.save(calendar)
        asyncio.create_task(self._generate_week_story(calendar, week_start, now))

    async def _generate_week_story(
        self,
        calendar: Calendar,
        week_start: date,
        now: datetime,
    ) -> None:
        with logfire.span("generate_week_story", week_start=str(week_start)):
            try:
                occurs_at, anchor = _pick_story_slot(calendar, week_start, now)
                avoid = await self._story_store.recent_summaries(
                    config.STORY_AVOID_RECENT_LIMIT
                )
                story = await self._story_generator.generate(
                    week_start,
                    self._hobby_store.load(),
                    calendar.home_location,
                    occurs_at,
                    anchor,
                    avoid,
                    now,
                )
                if story is None:
                    return
                story.image_path = await self._render_story_image(story)
                await self._story_store.add(story)
            except Exception:
                logger.exception("Failed to generate story for week %s", week_start)
                return
            logger.info("Story for week %s happens %s", week_start, occurs_at)

    async def _render_story_image(self, story: Story) -> str | None:
        try:
            image_bytes = await generate_image(
                description=story.content,
                include_mugda=True,
                hobby=find_hobby(self._hobby_store.load(), story.hobby),
            )
        except Exception:
            logger.exception("Failed to render image for story %s", story.id)
            return None
        config.STORY_IMAGE_PATH.mkdir(parents=True, exist_ok=True)
        path = config.STORY_IMAGE_PATH / f"{story.id}.jpg"
        path.write_bytes(image_bytes)
        return str(path)

    async def on_ready(self) -> None:
        logger.info(
            "Logged in as %s (id=%s)", self.user, self.user.id if self.user else None
        )

    async def on_message(self, message: discord.Message) -> None:
        if message.author == self.user:
            return

        if not await self._is_directed_at_bot(message):
            await self._maybe_chime_in(message)
            return

        with logfire.span(
            "on_message",
            author_id=message.author.id,
            channel_id=message.channel.id,
            message_id=message.id,
        ):
            photo_cooldown = self._photo_cooldown_store.load()
            photo_cooldown.messages_since_photo += 1
            self._photo_cooldown_store.save(photo_cooldown)
            self._queue.add(message)

            async with self._response_lock:
                if self._resting:
                    logger.debug("Resting; queued message from %s", message.author.id)
                    return
                if not await self._attempt_response():
                    self._resting = True
                    logger.info(
                        "Holding off replying for now; will catch up after a rest"
                    )
                    asyncio.create_task(self._rest_and_respond())

    def _photo_hint_for_message(self) -> str:
        photo_cooldown = self._photo_cooldown_store.load()
        if photo_cooldown.messages_since_photo >= photo_cooldown.cooldown:
            return prompts.PHOTO_HINT
        return ""

    def _on_photo_taken(self) -> None:
        self._photo_cooldown_store.save(PhotoCooldown())

    def _directory(self) -> Directory:
        return Directory(
            {
                str(member.id): member.display_name
                for guild in self.guilds
                for member in guild.members
            }
        )

    def _server_emojis_for_message(self, channel: discord.abc.Messageable) -> list[str]:
        self._messages_since_emoji_reminder += 1
        if self._messages_since_emoji_reminder < config.SERVER_EMOJI_REMINDER_INTERVAL:
            return []
        self._messages_since_emoji_reminder = 0
        guild = getattr(channel, "guild", None)
        if guild is None:
            return []
        return [str(emoji) for emoji in guild.emojis]

    def _onboarding_active(self) -> bool:
        join_times = [
            guild.me.joined_at
            for guild in self.guilds
            if guild.me is not None and guild.me.joined_at is not None
        ]
        if not join_times:
            return False
        return discord.utils.utcnow() - min(join_times) < config.ONBOARDING_PERIOD

    async def _resolve_replies(
        self, messages: list[discord.Message]
    ) -> dict[int, discord.Message]:
        resolved: dict[int, discord.Message] = {}
        for message in messages:
            replied_to = await resolve_reply(message)
            if replied_to is not None:
                resolved[message.id] = replied_to
        return resolved

    def _format(
        self, message: discord.Message, replies: dict[int, discord.Message]
    ) -> str:
        replied_to = replies.get(message.id)
        return format_message(
            message,
            own=message.author == self.user,
            replied_to=replied_to,
            replied_to_own=replied_to is not None and replied_to.author == self.user,
        )

    def _format_history(
        self, message: discord.Message, replies: dict[int, discord.Message]
    ) -> str:
        line = self._format(message, replies)
        is_other_bot = message.author.bot and message.author != self.user
        if is_other_bot and len(line) > config.HISTORY_BOT_MESSAGE_MAX_LENGTH:
            line = line[: config.HISTORY_BOT_MESSAGE_MAX_LENGTH].rstrip() + "…"
        return line

    async def _gather_images(
        self,
        messages: list[discord.Message],
        history_messages: list[discord.Message],
        replies: dict[int, discord.Message],
    ) -> list[MessageImage]:
        images = await recent_message_images(
            history_messages, config.HISTORY_IMAGE_LIMIT
        )
        # Only what the new messages point at: chasing the reply targets of the whole
        # history would flood her with pictures nobody asked her to look at.
        targets = [replies[m.id] for m in messages if m.id in replies]
        already_gathered = {image.message_id for image in images} | {
            m.id for m in messages
        }
        images.extend(
            await reply_target_images(
                targets, already_gathered, config.REPLY_IMAGE_LIMIT
            )
        )
        for message in messages:
            images.extend(await message_images(message))
        return images

    async def _attempt_response(self) -> bool:
        if len(self._queue) == 0:
            return True
        now = clock.now()
        if not is_awake(now):
            logger.debug(
                "Asleep; %d message(s) waiting until morning", len(self._queue)
            )
            return False
        async with self._state_lock:
            mood = refresh_mood(
                self._mood_store.load(), now, self._calendar_store.load()
            )
            self._mood_store.save(mood)

        onboarding_active = self._onboarding_active()
        mood_factor = 0.5 + (mood.value / 100.0)
        if onboarding_active:
            mood_factor *= config.ONBOARDING_RESPONSE_BOOST
        # Quadratic falloff: a few messages barely dent her, but odds drop sharply
        # as fatigue nears FATIGUE_MAX, where she stops replying right away.
        fatigue_factor = max(0.0, 1.0 - (mood.fatigue / FATIGUE_MAX) ** 2)
        should_respond = random.random() < mood_factor * fatigue_factor
        with logfire.span(
            "attempt_response",
            mood=mood.value,
            fatigue=mood.fatigue,
            onboarding_active=onboarding_active,
            should_respond=should_respond,
        ):
            if not should_respond:
                return False
            message_count = len(self._queue)
            async with self._state_lock:
                self._mood_store.save(
                    add_fatigue(self._mood_store.load(), message_count)
                )
            for channel, messages in self._queue.flush().items():
                with logfire.span(
                    "respond_to_channel",
                    channel_id=channel.id,
                    message_count=len(messages),
                ) as span:
                    history_messages = current_conversation(
                        [
                            m
                            async for m in channel.history(
                                limit=config.CHANNEL_HISTORY_LIMIT,
                                before=discord.Object(id=messages[0].id),
                            )
                        ],
                        config.CHANNEL_HISTORY_MIN,
                        config.CONVERSATION_GAP,
                    )
                    replies = await self._resolve_replies(messages + history_messages)
                    formatted = [self._format(m, replies) for m in messages]
                    history = [
                        self._format_history(m, replies)
                        for m in reversed(history_messages)
                    ]
                    images = await self._gather_images(
                        messages, history_messages, replies
                    )
                    author_ids = list(dict.fromkeys(str(m.author.id) for m in messages))
                    memories = await self._memory_store.retrieve(
                        [
                            (text, str(m.author.id))
                            for text, m in zip(formatted, messages)
                        ]
                    )
                    relations = [self._relation_store.load(uid) for uid in author_ids]
                    can_ignore = may_ignore(relations, self._ignore_store.load(), now)
                    commitments = [
                        c
                        for c in self._commitment_store.load().open_entries()
                        if c.user_id in author_ids
                    ]
                    span.set_attribute("memories", len(memories))
                    span.set_attribute("images", len(images))
                    shared_ending = await self._reply_shape_labeller.label(
                        own_messages(history)
                    )
                    span.set_attribute("shared_ending", shared_ending or "")
                    bold = await self._wants_bold_model(history, formatted)
                    span.set_attribute("bold", bold)
                    directory = self._directory()
                    result = await self._compose(
                        formatted,
                        channel,
                        channel.id,
                        now,
                        memories,
                        relations,
                        mood,
                        photo_hint=self._photo_hint_for_message(),
                        images=images,
                        waiting_since=min(
                            clock.to_local(m.created_at) for m in messages
                        ),
                        history=history,
                        shared_ending=shared_ending,
                        commitments=commitments,
                        directory=directory,
                        can_ignore=can_ignore,
                        bold=bold,
                    )
                    span.set_attribute("photo", result.photo is not None)
                    span.set_attribute("ignored", result.ignored)
                    span.set_attribute("reaction", result.reaction or "")
                    outcome = await self._deliver(
                        result, channel, messages, author_ids, directory, now
                    )
                    asyncio.create_task(
                        self._update_relations(relations, messages, outcome)
                    )
            return True

    async def _deliver(
        self,
        result: LLMResult,
        channel: "MessageableChannel",
        messages: list[discord.Message],
        author_ids: list[str],
        directory: Directory,
        now: datetime,
    ) -> str:
        """Send her reply, or carry out whichever wordless answer she chose instead.

        Returns what the relation updater should read as her side of the exchange:
        going quiet is still a response to judge her attitude on.
        """
        if result.ignored:
            await self._record_ignore(author_ids, now)
            logger.info(
                "Ignored %d message(s) from %s in channel %s",
                len(messages),
                ", ".join(author_ids),
                channel.id,
            )
            return IGNORED_OUTCOME
        if result.reaction is not None:
            logger.info(
                "Answered %d message(s) in channel %s with a %s reaction",
                len(messages),
                channel.id,
                result.reaction,
            )
            return (
                f"(you didn't write anything — you just reacted with {result.reaction})"
            )
        await self._say(channel, channel.id, result, directory)
        asyncio.create_task(self._store_memories(messages, result.output, author_ids))
        return result.output

    async def _record_ignore(self, user_ids: list[str], now: datetime) -> None:
        async with self._state_lock:
            log = record_ignore(self._ignore_store.load(), user_ids, now)
            self._ignore_store.save(log)

    async def _store_memories(
        self, messages: list[discord.Message], bot_response: str, user_ids: list[str]
    ) -> None:
        conversation = [
            {"role": "user", "content": format_message(m)} for m in messages
        ]
        conversation.append({"role": "assistant", "content": bot_response})
        try:
            await self._memory_store.store(conversation, user_ids=user_ids)
        except Exception:
            logger.exception("Failed to store memories for user_ids=%s", user_ids)

    async def _update_relations(
        self,
        relations: list[Relation],
        messages: list[discord.Message],
        bot_response: str,
    ) -> None:
        conversation = [
            {"role": "user", "content": format_message(m)} for m in messages
        ]
        conversation.append({"role": "assistant", "content": bot_response})
        try:
            own_interests = [
                hobby.name for hobby in self._hobby_store.load().entries
            ] + [
                f"{preference.topic}: {preference.stance}"
                for preference in self._preference_store.load().entries
            ]
            for relation in relations:
                with logfire.span("update_relation", user_id=relation.user_id) as span:
                    update = await self._relation_updater.update(
                        relation, conversation, own_interests
                    )
                    if update is None:
                        continue
                    updated = apply_update(relation, update)
                    self._relation_store.save(updated)
                    span.set_attribute("attitude_delta", update.attitude_delta)
                    span.set_attribute("attitude", updated.attitude)
                    span.set_attribute("reason", update.reason)
                    logger.debug(
                        "Updated relation for user_id=%s: attitude %.1f -> %.1f "
                        "(%+d: %s)",
                        relation.user_id,
                        relation.attitude,
                        updated.attitude,
                        update.attitude_delta,
                        update.reason,
                    )
                    # Mood reacts to the moment, so it gets the raw judged delta
                    # rather than the deliberately slow change actually applied to
                    # attitude.
                    if update.attitude_delta != 0:
                        async with self._state_lock:
                            mood = apply_interaction_delta(
                                self._mood_store.load(), update.attitude_delta
                            )
                            self._mood_store.save(mood)
                        logger.debug(
                            "Mood adjusted by interaction delta=%d: %.1f",
                            update.attitude_delta,
                            mood.value,
                        )
        except Exception:
            logger.exception(
                "Failed to update relations for user_ids=%s",
                [relation.user_id for relation in relations],
            )

    def _rest_delay_minutes(self, now: datetime) -> float:
        if not is_awake(now):
            # Sleeping through it in one go rather than waking every few minutes,
            # and answering a little after she gets up rather than on the hour.
            return _minutes_until_awake(now) + random.uniform(
                0.0, config.WAKE_UP_JITTER_MINUTES
            )
        mood = self._mood_store.load()
        mood_rest_factor = 1.5 - (mood.value / 100.0)
        max_delay = max(3.0, 5.0 * mood.fatigue * mood_rest_factor)
        delay_divisor = (
            config.ONBOARDING_REST_DELAY_DIVISOR if self._onboarding_active() else 1.0
        )
        return random.uniform(3.0 / delay_divisor, max_delay / delay_divisor)

    async def _rest_and_respond(self) -> None:
        # Runs detached, and _resting is set before it starts. Clearing the flag
        # in `finally` rather than only on success is what keeps a failure here
        # from wedging her into permanent silence: every reply path checks
        # _resting first, and nothing else ever resets it.
        try:
            while True:
                actual_delay = self._rest_delay_minutes(clock.now())
                self._next_attempt_at = clock.now() + timedelta(minutes=actual_delay)
                await asyncio.sleep(actual_delay * 60.0)

                # Fatigue recovers on its own while she waits: each attempt refreshes
                # the mood, which decays fatigue over the elapsed time.
                async with self._response_lock:
                    if await self._attempt_response():
                        return
        except Exception:
            logger.exception("Rest loop failed; going back to replying normally")
        finally:
            self._resting = False
            self._next_attempt_at = None

    async def _is_directed_at_bot(self, message: discord.Message) -> bool:
        if self.user is not None and self.user in message.mentions:
            return True
        return await self._is_reply_to_bot(message)

    async def _is_reply_to_bot(self, message: discord.Message) -> bool:
        reference = message.reference
        if reference is None or self.user is None:
            return False
        resolved = reference.resolved
        if isinstance(resolved, discord.Message):
            return resolved.author == self.user
        # resolved is None when the replied-to message isn't cached; fetch it so
        # replies to older bot messages are still recognised.
        if resolved is None and reference.message_id is not None:
            try:
                referenced = await message.channel.fetch_message(reference.message_id)
            except discord.HTTPException:
                return False
            return referenced.author == self.user
        return False


def build() -> LivingBot:
    intents = discord.Intents.default()
    intents.message_content = True
    # Needed to populate guild.members (used by the scheduled-posts mention
    # dropdown); must also be enabled as a privileged intent in the Discord
    # Developer Portal or the gateway will reject the connection.
    intents.members = True
    statement_store = StatementStore(config.STATEMENT_DATA_PATH)
    llm_client = LLMClient.create(statement_store)
    memory_store = MemoryStore.create(config.MEMORY_DATA_PATH)
    relation_store = RelationStore(config.RELATION_DATA_PATH)
    relation_updater = RelationUpdater.create()
    calendar_store = CalendarStore(config.CALENDAR_DATA_PATH, config.HOME_LOCATION)
    activity_notes_store = ActivityNotesStore(config.ACTIVITY_NOTES_DATA_PATH)
    week_planner = WeekPlanner.create()
    inventory_store = InventoryStore.create(config.INVENTORY_DATA_PATH)
    spending_store = SpendingStore(config.SPENDING_DATA_PATH)
    hobby_store = HobbyStore(config.HOBBY_DATA_PATH, config.DEFAULT_HOBBIES)
    story_store = StoryStore.create(config.STORY_DATA_PATH)
    story_generator = StoryGenerator.create()
    mood_store = MoodStore(config.MOOD_DATA_PATH)
    preference_store = PreferenceStore(config.PREFERENCE_DATA_PATH)
    photo_cooldown_store = PhotoCooldownStore(config.PHOTO_COOLDOWN_DATA_PATH)
    ignore_store = IgnoreStore(config.IGNORE_DATA_PATH)
    commitment_store = CommitmentStore(config.COMMITMENT_DATA_PATH)
    commitment_timing_judge = CommitmentTimingJudge.create()
    reply_shape_labeller = ReplyShapeLabeller.create()
    spontaneous_store = SpontaneousStore(config.SPONTANEOUS_DATA_PATH)
    scheduled_post_store = ScheduledPostStore(config.SCHEDULED_POST_DATA_PATH)
    lift_store = LiftStore(config.LIFT_DATA_PATH)
    spice_classifier = SpiceClassifier.create()
    chime_in_judge = ChimeInJudge.create()
    server_summary_store = ServerSummaryStore(config.SERVER_SUMMARY_DATA_PATH)
    server_summarizer = ServerSummarizer.create()
    return LivingBot(
        llm_client=llm_client,
        memory_store=memory_store,
        relation_store=relation_store,
        relation_updater=relation_updater,
        calendar_store=calendar_store,
        activity_notes_store=activity_notes_store,
        week_planner=week_planner,
        inventory_store=inventory_store,
        spending_store=spending_store,
        hobby_store=hobby_store,
        story_store=story_store,
        story_generator=story_generator,
        mood_store=mood_store,
        preference_store=preference_store,
        photo_cooldown_store=photo_cooldown_store,
        ignore_store=ignore_store,
        commitment_store=commitment_store,
        commitment_timing_judge=commitment_timing_judge,
        reply_shape_labeller=reply_shape_labeller,
        spontaneous_store=spontaneous_store,
        scheduled_post_store=scheduled_post_store,
        lift_store=lift_store,
        spice_classifier=spice_classifier,
        chime_in_judge=chime_in_judge,
        server_summary_store=server_summary_store,
        server_summarizer=server_summarizer,
        statement_store=statement_store,
        intents=intents,
    )


def run() -> None:
    configure_logfire()
    token = os.environ["DISCORD_BOT_TOKEN"]
    bot = build()
    bot.run(token, log_handler=None)
