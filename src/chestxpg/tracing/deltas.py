"""State deltas for per-step trace records (spec §12.3; decision 0013). Stub."""

from pydantic import BaseModel, ConfigDict

from chestxpg.state.models import State


class StateDelta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def diff_states(before: State, after: State) -> StateDelta:
    raise NotImplementedError


def apply_delta(state: State, delta: StateDelta) -> State:
    raise NotImplementedError
