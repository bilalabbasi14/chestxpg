"""ASSESS_REGION runner: request, retry, per-item parsing, recording (spec §5.2)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import State


class AssessRunner:
    """One region read of the node's covered regions."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError
