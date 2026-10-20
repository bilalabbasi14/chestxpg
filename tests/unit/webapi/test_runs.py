"""Run, study and step endpoints on a demo run written by the demo script and on fixture runs
with a recovered rerun (spec §12.3; decisions 0011, 0013)."""

from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from chestxpg.state import State
from chestxpg.tracing import StudyRecord, load_run
from tests.unit.webapi.conftest import (
    DEMO_RUN,
    DEMO_SCENARIOS,
    LEGACY_DECISIONS_RUN,
    NO_STEPS_RUN,
    RERUN_RUN,
    RERUN_STUDY,
    get_json,
    study_hash,
)

# ---------------------------------------------------------------------------
# run list and run detail
# ---------------------------------------------------------------------------


def test_run_list_shows_only_runs_with_a_manifest(seed_client: Any) -> None:
    runs = get_json(seed_client, "/runs")["runs"]

    assert [r["run"] for r in runs] == [DEMO_RUN]  # no "no-manifest", no stray file
    (run,) = runs
    assert run["run_id"] == DEMO_RUN
    assert run["graph_id"] == "seed-v0-draft"
    assert run["arm"] == "D" and run["split"] == "DEV"
    assert run["code_version"] == "test"
    assert run["n_studies"] == 5
    assert run["steps_available"] is True
    assert run["problems"] == [] and run["error"] is None


def test_backend_kind_scripted_is_visible_in_list_and_detail(seed_client: Any) -> None:
    (listed,) = get_json(seed_client, "/runs")["runs"]
    detail = get_json(seed_client, f"/runs/{DEMO_RUN}")

    assert listed["backend_kind"] == "scripted" and listed["simulated"] is True
    assert detail["backend_kind"] == "scripted" and detail["simulated"] is True
    assert detail["manifest"]["config"]["backend_kind"] == "scripted"
    assert detail["summary"]["backend_kind"] == "scripted"


def test_run_detail_has_manifest_and_summary(seed_client: Any, seed_runs_dir: Path) -> None:
    detail = get_json(seed_client, f"/runs/{DEMO_RUN}")
    summary = detail["summary"]
    (group,) = summary["groups"]

    assert detail["run"] == DEMO_RUN
    assert detail["manifest"]["run_id"] == DEMO_RUN
    assert summary["vocabulary_checked"] is True
    assert group["n_studies"] == 5
    assert group["region_coverage"]["value"] == 1.0
    assert detail["problems"] == []


def test_fixture_run_summary_uses_the_matching_vocabulary(fixture_client: Any) -> None:
    """The fixture runs were logged with the fixture vocabulary, which is the app's."""
    detail = get_json(fixture_client, f"/runs/{RERUN_RUN}")

    assert detail["summary"]["vocabulary_checked"] is True
    assert detail["summary"]["groups"][0]["n_studies"] == 1


# ---------------------------------------------------------------------------
# studies
# ---------------------------------------------------------------------------


def test_study_list_has_hashes_and_an_outcome_overview(seed_client: Any) -> None:
    studies = get_json(seed_client, f"/runs/{DEMO_RUN}/studies")["studies"]

    assert [s["study_hash"] for s in studies] == [study_hash(n) for n in DEMO_SCENARIOS]
    for study in studies:
        assert study["final_outcome"] == "ok"
        assert study["failure_codes"] == []
        assert study["regions_assessed"] == 7 and study["regions_not_assessed"] == 0
        assert study["attempts"] == 1
        assert study["calls"] > 0 and study["report_sentences"] > 0
    assert {s["study_normal"] for s in studies} == {"true", "false"}


def test_study_list_of_a_rerun(fixture_client: Any) -> None:
    (study,) = get_json(fixture_client, f"/runs/{RERUN_RUN}/studies")["studies"]

    assert study["study_hash"] == RERUN_STUDY
    assert study["attempts"] == 2
    assert study["failure_codes"] == ["system_fail"]


def test_study_detail_is_the_study_record(seed_client: Any, seed_runs_dir: Path) -> None:
    run = load_run(seed_runs_dir / DEMO_RUN)
    for record in run.studies:
        body = get_json(seed_client, f"/runs/{DEMO_RUN}/studies/{record.study_hash}")
        assert StudyRecord.model_validate(body) == record


# ---------------------------------------------------------------------------
# steps: joined calls and decisions, replayed state
# ---------------------------------------------------------------------------

Key = tuple[int, str, int]


def _key(item: dict[str, Any]) -> Key:
    record = item["record"]
    return (record["attempt"], record["kind"], record["step"])


def _check_join(body: dict[str, Any], run_dir: Path, study: str) -> None:
    """Every call and decision of the study sits in exactly one node item with its own
    (attempt, step) / (step, node); study_start and study_end items carry none."""
    run = load_run(run_dir)
    items = body["steps"]
    keys = [_key(i) for i in items]
    assert len(keys) == len(set(keys))
    assert body["unjoined_calls"] == [] and body["unjoined_decisions"] == []

    joined_calls = [c for i in items for c in i["calls"]]
    assert sorted(c["call_id"] for c in joined_calls) == sorted(
        c.call_id for c in run.calls if c.study_hash == study
    )
    joined_decisions = [d for i in items for d in i["decisions"]]
    assert len(joined_decisions) == len([d for d in run.decisions if d.study_hash == study])
    for item in items:
        attempt, kind, step = _key(item)
        if kind != "node":
            assert item["calls"] == [] and item["decisions"] == []
        for call in item["calls"]:
            assert (call["attempt"], call["step"]) == (attempt, step)
            assert call["node_id"] == item["record"]["node_id"]
        for decision in item["decisions"]:
            assert decision["step"] == step
            assert decision["decision_node"] == item["record"]["node_id"]
            assert decision["attempt"] in (attempt, None)  # None: logs before the field


@pytest.mark.integrity
@pytest.mark.parametrize("scenario", DEMO_SCENARIOS)
def test_demo_steps_join_and_replay_to_the_final_state(
    seed_client: Any, seed_runs_dir: Path, scenario: str
) -> None:
    study = study_hash(scenario)
    body = get_json(seed_client, f"/runs/{DEMO_RUN}/studies/{study}/steps")
    record = next(s for s in load_run(seed_runs_dir / DEMO_RUN).studies if s.study_hash == study)
    items = body["steps"]

    assert body["available"] is True and body["replay_error"] is None
    assert body["final_attempt"] == 1
    assert body["replay_matches_final"] is True
    assert items[0]["record"]["kind"] == "study_start"
    assert items[-1]["record"]["kind"] == "study_end"
    assert State.model_validate(items[0]["state_after"]) == State.model_validate(
        items[0]["record"]["initial_state"]
    )
    assert State.model_validate(items[-1]["state_after"]) == record.final_state
    assert [i["record"]["node_id"] for i in items if i["record"]["kind"] == "node"] == [
        p.node_id for p in record.path
    ]
    _check_join(body, seed_runs_dir / DEMO_RUN, study)


@pytest.mark.integrity
def test_advised_zoom_decision_is_on_its_decide_step(seed_client: Any) -> None:
    study = study_hash("consolidation-right-indeterminate")
    items = get_json(seed_client, f"/runs/{DEMO_RUN}/studies/{study}/steps")["steps"]
    (decide,) = [i for i in items if i["record"]["node_id"] == "decide_lung_right"]
    (decision,) = decide["decisions"]

    assert decision["chosen_action"] == "zoom_consolidation_right"
    assert decision["adherence"] is True
    (zoom,) = [i for i in items if i["record"]["node_id"] == "zoom_consolidation_right"]
    assert [c["template_id"] for c in zoom["calls"]] == ["zoom:CONSOLIDATION"]


@pytest.mark.integrity
def test_rerun_steps_are_keyed_by_attempt_kind_and_step(
    fixture_client: Any, fixture_dirs: tuple[Path, Path]
) -> None:
    """study_start, node and study_end records share step numbers, and attempt 2 repeats
    attempt 1's steps: only (attempt, kind, step) is unique."""
    body = get_json(fixture_client, f"/runs/{RERUN_RUN}/studies/{RERUN_STUDY}/steps")
    items = body["steps"]
    kinds = Counter((i["record"]["attempt"], i["record"]["kind"]) for i in items)

    assert kinds[(1, "study_start")] == kinds[(2, "study_start")] == 1
    assert kinds[(2, "study_end")] == 1 and kinds[(1, "study_end")] == 0
    assert body["final_attempt"] == 2
    assert body["replay_matches_final"] is True
    steps_0 = [_key(i) for i in items if i["record"]["step"] == 0]
    assert steps_0 == [(1, "study_start", 0), (1, "node", 0), (2, "study_start", 0), (2, "node", 0)]
    for attempt in (1, 2):
        assert any(i["decisions"] for i in items if i["record"]["attempt"] == attempt)
        assert any(i["calls"] for i in items if i["record"]["attempt"] == attempt)
    _check_join(body, fixture_dirs[1] / RERUN_RUN, RERUN_STUDY)


@pytest.mark.integrity
def test_each_attempt_replays_from_its_own_study_start(fixture_client: Any) -> None:
    items = get_json(fixture_client, f"/runs/{RERUN_RUN}/studies/{RERUN_STUDY}/steps")["steps"]
    second_start = next(
        i for i in items if (i["record"]["attempt"], i["record"]["kind"]) == (2, "study_start")
    )
    last_of_first = [i for i in items if i["record"]["attempt"] == 1][-1]

    assert second_start["state_after"] == second_start["record"]["initial_state"]
    assert last_of_first["state_after"] != second_start["state_after"]


def test_run_without_step_records_says_so(fixture_client: Any) -> None:
    body = get_json(fixture_client, f"/runs/{NO_STEPS_RUN}/studies/{RERUN_STUDY}/steps")
    (listed,) = [r for r in get_json(fixture_client, "/runs")["runs"] if r["run"] == NO_STEPS_RUN]

    assert body["available"] is False
    assert body["steps"] == []
    assert "steps.jsonl" in body["note"]
    assert listed["steps_available"] is False


def _decision_keys(body: dict[str, Any]) -> list[tuple[Key, str]]:
    return [(_key(i), d["chosen_action"]) for i in body["steps"] for d in i["decisions"]]


@pytest.mark.integrity
def test_decisions_join_by_attempt_step_and_node(fixture_client: Any) -> None:
    body = get_json(fixture_client, f"/runs/{RERUN_RUN}/studies/{RERUN_STUDY}/steps")
    joined = [(_key(i), d) for i in body["steps"] for d in i["decisions"]]

    assert joined and all(d["attempt"] == key[0] for key, d in joined)
    assert {key[0] for key, _ in joined} == {1, 2}


@pytest.mark.integrity
def test_decisions_without_attempt_fall_back_to_log_order(fixture_client: Any) -> None:
    """Logs written before decision records carried `attempt` join to the same steps."""
    keyed = get_json(fixture_client, f"/runs/{RERUN_RUN}/studies/{RERUN_STUDY}/steps")
    legacy = get_json(fixture_client, f"/runs/{LEGACY_DECISIONS_RUN}/studies/{RERUN_STUDY}/steps")

    assert all(d["attempt"] is None for i in legacy["steps"] for d in i["decisions"])
    assert legacy["unjoined_decisions"] == []
    assert _decision_keys(legacy) == _decision_keys(keyed)


def test_a_decision_with_an_attempt_never_falls_back(fixture_dirs: tuple[Path, Path]) -> None:
    """A decision whose (attempt, step, node) has no step record stays unjoined, even when
    log-order matching would find a step for it."""
    from chestxpg.webapi.steps import study_steps

    run = load_run(fixture_dirs[1] / RERUN_RUN)
    (study,) = run.studies
    first = run.decisions[0]
    moved = first.model_copy(update={"attempt": 7})
    run = run.model_copy(update={"decisions": [moved, *run.decisions[1:]]})

    body = study_steps(RERUN_RUN, run, study)
    assert body.unjoined_decisions == [moved]
    assert all(d != moved for item in body.steps for d in item.decisions)
