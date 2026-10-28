"""Study records log every report version (spec §12.3 "report versions"; decision 0011)."""

from chestxpg.enums import Arm, Split
from chestxpg.executor._trace import TraceContext
from chestxpg.state import Report, State
from chestxpg.vocab import Vocabulary
from tests.fakes.tracer import InMemoryTracer
from tests.unit.executor.conftest import STUDY, make_graph


def _state(report: Report | None, versions: list[Report]) -> State:
    state = State(
        study_id=STUDY.study_id,
        split=Split.DEV,
        arm=Arm.D,
        graph_id="g",
        vocabulary_version="v",
        report=report,
    )
    state.report_versions = versions
    return state


def _logged_versions(vocab: Vocabulary, state: State) -> list[Report]:
    tracer = InMemoryTracer()
    TraceContext(
        tracer=tracer, run_id="run", graph=make_graph(), vocabulary=vocab, study=STUDY
    ).log_study(state, wall_clock_s=0.0)
    (record,) = tracer.studies
    return record.report_versions


def test_every_report_version_is_logged(vocab: Vocabulary) -> None:
    """A regenerated report: the first draft and the final version are both logged."""
    first, final = Report(text="a", version=1), Report(text="b", version=2)

    assert _logged_versions(vocab, _state(final, [first, final])) == [first, final]


def test_final_report_not_in_the_versions_is_appended(vocab: Vocabulary) -> None:
    """E.g. the empty report after a system failure (§5.2), set without a version."""
    first, empty = Report(text="a", version=1), Report(text="", version=1)

    assert _logged_versions(vocab, _state(empty, [first])) == [first, empty]
    assert _logged_versions(vocab, _state(empty, [])) == [empty]


def test_no_report_logs_no_versions(vocab: Vocabulary) -> None:
    assert _logged_versions(vocab, _state(None, [])) == []
