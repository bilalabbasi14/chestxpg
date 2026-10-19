"""ZOOM, PROBE and SECOND_READ runners: support on existing entries (spec §3.2, §5.3)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.executor.runners._config import RunnerConfig
from chestxpg.state.models import State


class ZoomRunner:
    """Targeted crop read of one concept."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError


class ProbeRunner:
    """The same targeted question k times."""

    def __init__(self, ctx: NodeContext, config: RunnerConfig) -> None:
        self.ctx = ctx
        self.config = config

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError


class SecondReadRunner:
    """Classifier read, label -> concept table."""

    def __init__(self, ctx: NodeContext, config: RunnerConfig) -> None:
        self.ctx = ctx
        self.config = config

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError
