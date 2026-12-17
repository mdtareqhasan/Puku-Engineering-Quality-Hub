"""Run/batch state machines (03 §3.3). Pure transitions, no I/O."""

from __future__ import annotations

from enum import Enum


class RunState(str, Enum):
    PLANNED = "PLANNED"
    PREFLIGHT = "PREFLIGHT"
    RUNNING = "RUNNING"
    COLLECTING = "COLLECTING"
    VERIFYING = "VERIFYING"
    SCORING = "SCORING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNSUPPORTED = "UNSUPPORTED"


TERMINAL_STATES = {RunState.COMPLETED, RunState.FAILED, RunState.CANCELLED, RunState.UNSUPPORTED}

_TRANSITIONS: dict[RunState, set[RunState]] = {
    RunState.PLANNED: {RunState.PREFLIGHT, RunState.UNSUPPORTED, RunState.CANCELLED},
    RunState.PREFLIGHT: {RunState.RUNNING, RunState.FAILED, RunState.CANCELLED, RunState.UNSUPPORTED},
    RunState.RUNNING: {RunState.COLLECTING, RunState.FAILED, RunState.CANCELLED},
    RunState.COLLECTING: {RunState.VERIFYING, RunState.FAILED, RunState.CANCELLED},
    RunState.VERIFYING: {RunState.SCORING, RunState.FAILED, RunState.CANCELLED},
    RunState.SCORING: {RunState.COMPLETED, RunState.FAILED},
    RunState.COMPLETED: set(),
    RunState.FAILED: set(),
    RunState.CANCELLED: set(),
    RunState.UNSUPPORTED: set(),
}


def can_transition(current: RunState, target: RunState) -> bool:
    return target in _TRANSITIONS.get(current, set())


class BatchState(str, Enum):
    PLANNED = "PLANNED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
