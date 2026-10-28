"""standard_runners() wiring (decision 0010)."""

from chestxpg.executor.runners import (
    CheckedTemplateWriter,
    ClassifierLabel,
    RunnerConfig,
    standard_runners,
)
from chestxpg.graph import NodeType
from chestxpg.vocab import Vocabulary

EXECUTOR_TYPES = {NodeType.START, NodeType.END, NodeType.DECIDE}


def test_every_node_type_but_second_read_has_a_runner(vocab: Vocabulary) -> None:
    runners = standard_runners(vocab)

    assert set(runners.factories) == set(NodeType) - EXECUTOR_TYPES - {NodeType.SECOND_READ}
    # budget exhaustion: the code template, checked as in F1 (CC-1)
    assert isinstance(runners.forced_template, CheckedTemplateWriter)


def test_second_read_runner_needs_a_classifier_table(vocab: Vocabulary) -> None:
    table = {"effusion": ClassifierLabel(concept="PLEURAL_FLUID", threshold=0.5)}

    assert (
        NodeType.SECOND_READ
        in standard_runners(vocab, RunnerConfig(classifier_table=table)).factories
    )
