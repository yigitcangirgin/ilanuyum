"""Match analysis status transitions."""

import enum


class MatchStatus(str, enum.Enum):  # noqa: UP042
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class InvalidTransition(Exception):
    pass


_ALLOWED: dict[MatchStatus, frozenset[MatchStatus]] = {
    MatchStatus.PENDING: frozenset({MatchStatus.RUNNING, MatchStatus.FAILED}),
    MatchStatus.RUNNING: frozenset({MatchStatus.DONE, MatchStatus.FAILED}),
    MatchStatus.DONE: frozenset(),
    MatchStatus.FAILED: frozenset(),
}


def transition(current: MatchStatus, target: MatchStatus) -> MatchStatus:
    if target not in _ALLOWED[current]:
        raise InvalidTransition(f"{current.value} -> {target.value}")
    return target
