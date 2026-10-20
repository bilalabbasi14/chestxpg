"""The shared logic the API reads through, exposed without copies (decision 0013, W2):
measures without writing, the structured graph diff behind render_diff, the B5 worst case
and the executor's reserve."""

from pathlib import Path
from typing import Any

import pytest

from chestxpg.graph import load_graph
from chestxpg.vocab import load_vocabulary
from tests.conftest import FIXTURES_DIR
from tests.unit.webapi.conftest import DEMO_RUN, FIXTURE_VOCAB, file_hashes

GRAPHS_PENDING = pytest.mark.xfail(strict=True, reason="graph helpers land in a later commit")
RUNS_PENDING = pytest.mark.xfail(strict=True, reason="run helpers land in a later commit")
VALID = FIXTURES_DIR / "graphs" / "valid"


@RUNS_PENDING
def test_measure_run_writes_nothing_and_equals_summarize(
    seed_runs_dir: Path, tmp_path: Path
) -> None:
    import shutil

    from chestxpg.tracing import measure_run, summarize

    run_dir = seed_runs_dir / DEMO_RUN
    before = file_hashes(run_dir)
    measured = measure_run(run_dir)
    assert file_hashes(run_dir) == before

    copy = tmp_path / DEMO_RUN
    shutil.copytree(run_dir, copy)
    assert summarize(copy) == measured


@GRAPHS_PENDING
def test_graph_diff_is_what_render_diff_renders() -> None:
    from chestxpg.viz import graph_diff, render_diff

    old, new = load_graph(VALID / "backbone.json"), load_graph(VALID / "merged_lungs.json")
    diff = graph_diff(old, new)
    markdown = render_diff(old, new)

    assert f"- nodes removed: {len(diff.nodes_removed)}" in markdown
    assert f"- edges added: {len(diff.edges_added)}" in markdown
    for node in diff.nodes_removed:
        assert node.id in markdown.replace("&#95;", "_")
    assert graph_diff(old, old).is_empty()


@GRAPHS_PENDING
@pytest.mark.parametrize(("name", "worst"), [("backbone", 22), ("merged_lungs", 20)])
def test_worst_case_calls_is_the_b5_bound(name: str, worst: int) -> None:
    from chestxpg.validation import worst_case_calls

    assert worst_case_calls(load_graph(VALID / f"{name}.json")) == worst


@GRAPHS_PENDING
def test_worst_case_calls_is_none_without_a_walkable_graph() -> None:
    from chestxpg.validation import worst_case_calls

    graph: Any = load_graph(FIXTURES_DIR / "graphs" / "invalid" / "B2_missing_end.json")
    assert worst_case_calls(graph) is None


@GRAPHS_PENDING
def test_reserve_at_start_is_the_executor_reserve() -> None:
    from chestxpg.executor import reserve_at_start

    graph = load_graph(VALID / "backbone.json")
    assert reserve_at_start(graph, load_vocabulary(FIXTURE_VOCAB)) == 4 * 2 + 1 + 1 + 3
