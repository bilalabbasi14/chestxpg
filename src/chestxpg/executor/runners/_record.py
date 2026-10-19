"""RECORD runner: the R6 bilateral merge (spec §3.2, §4.5; decisions 0005, 0007)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import State
from chestxpg.state.rules import merge_bilateral


class RecordRunner:
    """Runs merge_bilateral; no model call."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        return merge_bilateral(state, vocab=self.ctx.vocabulary), Outcome.OK
