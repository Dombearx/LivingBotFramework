from livingbot.style import split_into_messages, strip_long_dashes


def test_strip_long_dashes_spaced_em_dash_becomes_a_comma() -> None:
    result = strip_long_dashes("no trochę — sztanga robi swoje")

    assert result == "no trochę, sztanga robi swoje"


def test_strip_long_dashes_unspaced_dash_becomes_a_hyphen() -> None:
    result = strip_long_dashes("8–10 powtórzeń")

    assert result == "8-10 powtórzeń"


def test_split_into_messages_blank_line_starts_a_new_message() -> None:
    result = split_into_messages("to masa\n\nnie znasz się")

    assert result == ["to masa", "nie znasz się"]


def test_split_into_messages_single_newline_stays_in_one_message() -> None:
    result = split_into_messages("to masa\nnie znasz się")

    assert result == ["to masa\nnie znasz się"]


def test_split_into_messages_beyond_the_limit_merges_the_rest_into_the_last() -> None:
    result = split_into_messages("a\n\nb\n\nc\n\nd")

    assert result == ["a", "b", "c\nd"]
