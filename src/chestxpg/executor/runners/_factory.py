"""Builds the standard node runners for `execute()` (decision 0010)."""

from chestxpg.executor.interface import NodeContext, NodeRunner, NodeRunners, RunnerFactory
from chestxpg.executor.runners._assess import AssessRunner
from chestxpg.executor.runners._config import RunnerConfig
from chestxpg.executor.runners._final import FinalCheckRunner
from chestxpg.executor.runners._quality import QualityRunner
from chestxpg.executor.runners._reads import ProbeRunner, SecondReadRunner, ZoomRunner
from chestxpg.executor.runners._record import RecordRunner
from chestxpg.executor.runners._verify import VerifyRunner
from chestxpg.executor.runners._writer import TemplateWriter, WriterRunner
from chestxpg.graph.models import NodeType
from chestxpg.vocab.vocabulary import Vocabulary


def standard_runners(vocabulary: Vocabulary, config: RunnerConfig | None = None) -> NodeRunners:
    """A runner for every node type the executor does not run itself. SECOND_READ only
    with a classifier table (spec §20 #39 open); without one, a graph that uses it is
    refused by `execute` (no runner)."""
    config = config or RunnerConfig()

    def probe(ctx: NodeContext) -> NodeRunner:
        return ProbeRunner(ctx, config)

    def second_read(ctx: NodeContext) -> NodeRunner:
        return SecondReadRunner(ctx, config)

    factories: dict[NodeType, RunnerFactory] = {
        NodeType.QUALITY_CHECK: QualityRunner,
        NodeType.ASSESS_REGION: AssessRunner,
        NodeType.RECORD: RecordRunner,
        NodeType.ZOOM: ZoomRunner,
        NodeType.PROBE: probe,
        NodeType.VERIFY_EVIDENCE: VerifyRunner,
        NodeType.GENERATE_REPORT: WriterRunner,
        NodeType.FINAL_CHECK: FinalCheckRunner,
    }
    if config.classifier_table is not None:
        factories[NodeType.SECOND_READ] = second_read
    return NodeRunners(factories=factories, forced_template=TemplateWriter(vocabulary))
