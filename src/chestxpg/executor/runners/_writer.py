"""GENERATE_REPORT runner and the code template writer (spec §4.5, §5.1; decision 0010)."""

from chestxpg.enums import Outcome
from chestxpg.executor.interface import NodeContext
from chestxpg.state.models import ReportSentence, State
from chestxpg.vocab.vocabulary import Vocabulary


def plan_report(state: State, vocabulary: Vocabulary) -> list[ReportSentence]:
    """The report the evidence allows, in canonical order, rendered with the lexicon."""
    raise NotImplementedError


class TemplateWriter:
    """Code template report from the evidence (§5.2 forced template): no model call."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary

    def write(self, state: State) -> State:
        raise NotImplementedError


class WriterRunner:
    """Report writer: TextLLM constrained to the lexicon; code template on failure."""

    def __init__(self, ctx: NodeContext) -> None:
        self.ctx = ctx

    def run(self, state: State) -> tuple[State, Outcome]:
        raise NotImplementedError
