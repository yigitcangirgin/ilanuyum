"""Match analysis status machine: pending -> running -> done | failed."""

import pytest

from app.match_status import InvalidTransition, MatchStatus, transition

P, R, D, F = MatchStatus.PENDING, MatchStatus.RUNNING, MatchStatus.DONE, MatchStatus.FAILED


def test_values_are_plain_strings() -> None:
    # Veritabanında düz metin olarak saklanacaklar.
    assert [s.value for s in MatchStatus] == ["pending", "running", "done", "failed"]


@pytest.mark.parametrize(("current", "target"), [(P, R), (P, F), (R, D), (R, F)])
def test_allowed_transitions(current: MatchStatus, target: MatchStatus) -> None:
    assert transition(current, target) is target


@pytest.mark.parametrize(("current", "target"), [(D, R), (F, D), (P, D), (D, D), (R, P)])
def test_forbidden_transitions(current: MatchStatus, target: MatchStatus) -> None:
    with pytest.raises(InvalidTransition):
        transition(current, target)


@pytest.mark.parametrize("terminal", [D, F])
def test_terminal_states_allow_nothing(terminal: MatchStatus) -> None:
    for target in MatchStatus:
        with pytest.raises(InvalidTransition):
            transition(terminal, target)


def test_error_message_names_both_states() -> None:
    with pytest.raises(InvalidTransition, match="done -> running"):
        transition(D, R)
