"""VERIFY_EVIDENCE runner, variants V1-V3 (spec §5.4)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import State


class VerifyRunner:
    """Code conflict rules plus an advisory LLM review."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError
