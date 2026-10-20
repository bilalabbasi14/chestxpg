"""Replay of per-step trace records (spec §12.3; decision 0013). Stub."""

from collections.abc import Sequence

from chestxpg.state.models import State
from chestxpg.tracing.records import StepRecord


def replay(initial: State, steps: Sequence[StepRecord]) -> State:
    raise NotImplementedError


def replay_study(steps: Sequence[StepRecord], study_hash: str) -> State:
    raise NotImplementedError
