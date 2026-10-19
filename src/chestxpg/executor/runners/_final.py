"""FINAL_CHECK runner, variants F1-F4 (spec §5.5)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import State


class FinalCheckRunner:
    """Code checks, LLM contradiction review, regeneration."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError
