"""standard_runners() wiring (decision 0010)."""

from chestxpg.executor import NodeContext
from chestxpg.executor.runners import (
    CheckedTemplateWriter,
    ClassifierLabel,
    RunnerConfig,
    standard_runners,
)
from chestxpg.executor.runners._writer import ReportRunner
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph, NodeType
from chestxpg.vocab import Vocabulary
from tests.unit.executor.runners.conftest import STUDY, node_of

EXECUTOR_TYPES = {NodeType.START, NodeType.END, NodeType.DECIDE}


def test_every_node_type_but_second_read_has_a_runner(vocab: Vocabulary) -> None:
    runners = standard_runners(vocab)

    assert set(runners.factories) == set(NodeType) - EXECUTOR_TYPES - {NodeType.SECOND_READ}
    # budget exhaustion: the code template, checked as in F1 (CC-1)
    assert isinstance(runners.forced_template, CheckedTemplateWriter)


def test_generate_report_is_the_code_renderer(vocab: Vocabulary, graph: Graph) -> None:
    """Spec v0.7.3 W-1: no writer model; the runner renders in code."""
    ctx = NodeContext(
        node=node_of(graph, "generate"),
        graph=graph,
        vocabulary=vocab,
        backends=make_backends(),
        study=STUDY,
        step=0,
        calls_remaining=0,
        new_call_id=lambda: "c",
    )

    runner = standard_runners(vocab).factories[NodeType.GENERATE_REPORT](ctx)

    assert isinstance(runner, ReportRunner)


def test_second_read_runner_needs_a_classifier_table(vocab: Vocabulary) -> None:
    table = {"effusion": ClassifierLabel(concept="PLEURAL_FLUID", threshold=0.5)}

    assert (
        NodeType.SECOND_READ
        in standard_runners(vocab, RunnerConfig(classifier_table=table)).factories
    )
