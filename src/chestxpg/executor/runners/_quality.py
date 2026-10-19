"""QUALITY_CHECK runner (spec §3.2; quality_v1 undefined, decision 0010)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import State


class QualityRunner:
    """Stores the quality fields and region flags."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError
