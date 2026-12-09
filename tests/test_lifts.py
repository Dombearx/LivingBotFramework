from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from livingbot import config
from livingbot.lifts import (
    Lift,
    LiftEvent,
    LiftLog,
    LiftStore,
    build_lifts_block,
    pr_chance,
    train_session,
)

NOW = datetime(2026, 12, 9, 20, 0)


def one_lift_log(weight: float = 100.0) -> LiftLog:
    return LiftLog(
        lifts=[Lift(name="przysiad", weight_kg=weight, step_kg=5, ceiling_kg=150)]
    )


def test_pr_chance_at_the_ceiling_is_zero() -> None:
    lift = Lift(name="przysiad", weight_kg=150, step_kg=5, ceiling_kg=150)

    assert pr_chance(lift) == 0.0


def test_pr_chance_far_from_the_ceiling_is_the_full_chance() -> None:
    lift = Lift(name="przysiad", weight_kg=50, step_kg=5, ceiling_kg=150)

    assert pr_chance(lift) == config.LIFT_PR_CHANCE


@patch("livingbot.lifts.random")
def test_train_session_roll_under_the_pr_chance_adds_one_step(
    mock_random: MagicMock,
) -> None:
    mock_random.choice.side_effect = lambda lifts: lifts[0]
    mock_random.random.return_value = 0.0

    log = train_session(one_lift_log(), "s1", NOW)

    assert log.lifts[0].weight_kg == 105.0


@patch("livingbot.lifts.random")
def test_train_session_roll_under_the_pr_chance_records_a_pr(
    mock_random: MagicMock,
) -> None:
    mock_random.choice.side_effect = lambda lifts: lifts[0]
    mock_random.random.return_value = 0.0

    log = train_session(one_lift_log(), "s1", NOW)

    assert log.events == [
        LiftEvent(at=NOW, lift="przysiad", weight_kg=105.0, kind="pr")
    ]


@patch("livingbot.lifts.random")
def test_train_session_roll_in_the_miss_band_records_a_failed_attempt_one_step_up(
    mock_random: MagicMock,
) -> None:
    mock_random.choice.side_effect = lambda lifts: lifts[0]
    log = one_lift_log()
    mock_random.random.return_value = pr_chance(log.lifts[0]) + 0.01

    log = train_session(log, "s1", NOW)

    assert log.events == [
        LiftEvent(at=NOW, lift="przysiad", weight_kg=105.0, kind="missed")
    ]


@patch("livingbot.lifts.random")
def test_train_session_roll_above_both_bands_leaves_the_numbers_alone(
    mock_random: MagicMock,
) -> None:
    mock_random.choice.side_effect = lambda lifts: lifts[0]
    mock_random.random.return_value = 0.99

    log = train_session(one_lift_log(), "s1", NOW)

    assert (log.lifts[0].weight_kg, log.events) == (100.0, [])


@patch("livingbot.lifts.random")
def test_train_session_remembers_the_session_so_it_is_not_trained_twice(
    mock_random: MagicMock,
) -> None:
    mock_random.choice.side_effect = lambda lifts: lifts[0]
    mock_random.random.return_value = 0.99

    log = train_session(one_lift_log(), "s1", NOW)

    assert log.processed_session_ids == ["s1"]


@patch("livingbot.lifts.random")
def test_train_session_drops_events_older_than_the_retention(
    mock_random: MagicMock,
) -> None:
    mock_random.choice.side_effect = lambda lifts: lifts[0]
    mock_random.random.return_value = 0.99
    log = one_lift_log()
    old = NOW - config.LIFT_EVENT_RETENTION - timedelta(days=1)
    log.events.append(LiftEvent(at=old, lift="przysiad", weight_kg=95, kind="pr"))

    log = train_session(log, "s1", NOW)

    assert log.events == []


def test_build_lifts_block_lists_her_current_numbers() -> None:
    result = build_lifts_block(one_lift_log(), NOW)

    assert "przysiad 100 kg" in result


def test_build_lifts_block_mentions_a_recent_pr() -> None:
    log = one_lift_log(105)
    log.events.append(
        LiftEvent(at=NOW - timedelta(days=2), lift="przysiad", weight_kg=105, kind="pr")
    )

    result = build_lifts_block(log, NOW)

    assert "new PR on przysiad: 105 kg" in result


def test_build_lifts_block_leaves_out_events_outside_the_recent_window() -> None:
    log = one_lift_log(105)
    stale = NOW - config.LIFT_RECENT_WINDOW - timedelta(days=1)
    log.events.append(LiftEvent(at=stale, lift="przysiad", weight_kg=105, kind="pr"))

    result = build_lifts_block(log, NOW)

    assert "Recently" not in result


def test_lift_store_load_without_a_file_starts_from_her_default_lifts(
    tmp_path,
) -> None:
    store = LiftStore(tmp_path)

    log = store.load()

    assert [lift.name for lift in log.lifts] == [
        "przysiad",
        "wyciskanie leżąc",
        "martwy ciąg",
    ]


def test_lift_store_save_then_load_round_trips(tmp_path) -> None:
    store = LiftStore(tmp_path)
    log = one_lift_log(110)

    store.save(log)

    assert store.load() == log
