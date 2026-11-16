"""scripts/diagnose_run.py on synthetic run logs (decision 0019; spec v0.7 §5.2, §10.2, §12.3).

The run is the seed graph on scripted models whose replies, advice, controller reason and
final-check reason each hold a distinct marker string; afterwards the logs are edited so that
markers also stand in a node ID, a template ID, a model ID, a chosen action and a failure
detail. The diagnostics may print only values from closed sets (graph node IDs, listed template
IDs, vocabulary concepts, enum values, check names, reason kinds, schema field names), so no
marker, study hash, run ID or path may reach the output.
"""

import importlib.util
import itertools
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from chestxpg.backends.scripted import (
    ScriptedClassifier,
    ScriptedGuidance,
    ScriptedTextLLM,
    meta,
)
from chestxpg.backends.types import (
    ControllerContext,
    ControllerResponse,
    TextLLMRole,
    VLMRequest,
    VLMResponse,
)
from chestxpg.enums import Arm, Split
from chestxpg.executor import ExecutorConfig, StudyInput, execute
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    standard_runners,
)
from chestxpg.executor.scripted import make_backends
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.tracing import BACKEND_KIND, BackendKind, JsonlTracer, RunManifest
from chestxpg.vocab import load_vocabulary
from tests.conftest import REPO_ROOT, SPEC_VOCAB_PATH
from tests.fakes.runs import demo

PENDING = "there is no diagnose_run script yet"
MARK = "zzmk"
RUN_ID = f"{MARK}run"
STUDIES = ("a" * 64, "b" * 64)
VOCAB = load_vocabulary(SPEC_VOCAB_PATH)


def item(concept: str, **changes: Any) -> dict[str, Any]:
    base = {
        "region": "lung_right",
        "concept": concept,
        "assertion": "indeterminate",
        "side": "right",
        "zone": "lower",
        "severity": "n/a",
    }
    return {k: v for k, v in (base | changes).items() if v is not None}


class _ReplyVLM:
    """Replies by template ID, in order, the last repeating: (raw text, parsed object)."""

    def __init__(self, scripts: dict[str, list[tuple[str, dict[str, Any] | None]]]) -> None:
        self.scripts = scripts
        self.used: dict[str, int] = {}

    def query(self, request: VLMRequest) -> VLMResponse:
        replies = self.scripts[request.template_id]
        used = self.used.get(request.template_id, 0)
        self.used[request.template_id] = used + 1
        raw, parsed = replies[min(used, len(replies) - 1)]
        return VLMResponse(raw_output=raw, parsed=parsed, meta=meta())


class _MarkerController:
    """Takes the right-lung consolidation zoom when offered, else proceeds; its reason is a
    marker."""

    def choose(self, context: ControllerContext, admissible: Any) -> ControllerResponse:
        action = (
            "zoom_consolidation_right" if "zoom_consolidation_right" in admissible else "proceed"
        )
        return ControllerResponse(action=action, reason=f"{MARK}-controller-reason", meta=meta())


def _json(parsed: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    return json.dumps(parsed), parsed


def _scripts(troubled: bool) -> dict[str, list[tuple[str, dict[str, Any] | None]]]:
    script = demo()
    normal = script._normal_reads(VOCAB)
    scripts = {"quality_v1": [_json(script.QUALITY)]}
    for region, read in normal.items():
        scripts[f"assess_region:{region}"] = [_json(read)]
    if not troubled:
        return scripts
    scripts["assess_region:lung_right"] = [
        _json(
            {
                "findings": [
                    item("CONSOLIDATION"),
                    {
                        "region": "lung_right",
                        "concept": "OTHER",
                        "other_text": f"{MARK}other",
                        "assertion": "present_probable",
                        "side": "right",
                    },
                    item(f"no {MARK}unmapped"),
                    item("LUNG_LESION", assertion=f"{MARK}enum"),
                    item("ATELECTASIS", zone=None),
                    item("EDEMA", side=7),
                    item("LUNG_OPACITY", region=f"{MARK}region"),
                    item("PNEUMOTHORAX", note=f"{MARK}note"),
                ],
                "yes_no": normal["lung_right"]["yes_no"],
            }
        )
    ]
    scripts["zoom:CONSOLIDATION"] = [
        _json({"assertion": "present_definite", "side": "right", "why": f"{MARK}zoom"})
    ]
    scripts["assess_region:heart"] = [(f"{MARK} prose and no object", None)]
    scripts["assess_region:heart:strict"] = [("", None)]
    scripts["assess_region:pleura"] = [_json({"yes_no": [], f"{MARK}key": 1})]
    scripts["assess_region:pleura:strict"] = [_json({"findings": [], "yes_no": []})]
    return scripts


def _run(out_root: Path) -> Path:
    script = demo()
    graph = script.demo_graph(GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR).get(script.GRAPH_ID))
    table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, VOCAB)
    runners = standard_runners(VOCAB, RunnerConfig(classifier_table=table))
    manifest = RunManifest.for_run(
        run_id=RUN_ID,
        arm=Arm.D,
        split=Split.PILOT,
        graph=graph,
        vocabulary=VOCAB,
        config={BACKEND_KIND: BackendKind.SCRIPTED.value, "note": f"{MARK}config"},
        code_version=f"{MARK}code",
    )
    ticks = itertools.count()
    clock = itertools.count()
    run_dir = out_root / RUN_ID
    with JsonlTracer(
        run_dir, manifest=manifest, clock=lambda: f"2026-11-17T00:00:{next(clock) % 60:02d}Z"
    ) as tracer:
        for study, troubled in zip(STUDIES, (True, False), strict=True):
            backends = make_backends(
                ScriptedGuidance([f"{MARK}advice Suggested action: {MARK}suggested"]),
                _MarkerController(),
                vlm=_ReplyVLM(_scripts(troubled)),
                text_llm=ScriptedTextLLM(
                    {
                        TextLLMRole.FINAL_CHECK: [
                            {
                                "contradiction": True,
                                "sentence_indices": [0],
                                "reason": f"{MARK}final",
                            }
                        ]
                    }
                ),
                classifier=ScriptedClassifier({"Cardiomegaly": 0.9}),
            )
            execute(
                graph,
                StudyInput(study_id=study, split=Split.PILOT, arm=Arm.D, image_ref=f"{MARK}image"),
                vocabulary=VOCAB,
                backends=backends,
                tracer=tracer,
                runners=runners,
                config=ExecutorConfig(run_id=RUN_ID, clock=lambda: float(next(ticks))),
            )
    _tamper(run_dir)
    return run_dir


def _edit_lines(path: Path, change: Any) -> None:
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    change(lines)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def _tamper(run_dir: Path) -> None:
    """Markers where only closed-set values belong."""

    def calls(lines: list[dict[str, Any]]) -> None:
        lines[0]["node_id"] = f"{MARK}node"
        lines[0]["template_id"] = f"{MARK}template"
        for line in lines:
            line["model_id"] = f"{MARK}model"

    def decisions(lines: list[dict[str, Any]]) -> None:
        lines[0]["chosen_action"] = f"{MARK}action"

    def studies(lines: list[dict[str, Any]]) -> None:
        lines[0]["final_state"]["failures"].append(
            {
                "step": 1,
                "node_id": "final_check",
                "code": "final_check_failed",
                "detail": f"traceability, {MARK}check",
            }
        )

    _edit_lines(run_dir / "calls.jsonl", calls)
    _edit_lines(run_dir / "decisions.jsonl", decisions)
    _edit_lines(run_dir / "studies.jsonl", studies)


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _run(tmp_path_factory.mktemp("diag"))


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "diagnose_run", REPO_ROOT / "scripts" / "diagnose_run.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _main(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code: int = _script().main(list(args))
    printed = capsys.readouterr()
    return code, printed.out + printed.err


def _leaks(text: str, run_dir: Path) -> list[str]:
    found = [MARK] if MARK in text else []
    found += [s for s in STUDIES if s in text]
    found += [p for p in (str(run_dir), str(run_dir.parent), run_dir.name) if p in text]
    found += re.findall(r"\b[0-9a-f]{64}\b", text)  # any hash: input, template, study
    return found


@pytest.fixture(scope="module")
def report(run_dir: Path) -> Iterator[dict[str, Any]]:
    from chestxpg.diagnostics import diagnose

    yield diagnose(run_dir, VOCAB).model_dump(mode="json")


# -- nothing but closed-set values is printed ---------------------------------------------------


@pytest.mark.xfail(strict=True, reason=PENDING)
@pytest.mark.parametrize("form", [(), ("--json",)], ids=["text", "json"])
def test_no_free_text_id_or_path_reaches_the_output(
    run_dir: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    code, output = _main(capsys, str(run_dir), *form)

    assert code == 0, output
    assert output.strip()
    assert _leaks(output, run_dir) == []


def test_the_logs_do_hold_every_marker_the_output_leaves_out(run_dir: Path) -> None:
    """The leak test means something only if the markers are in the logs."""
    logs = "".join(p.read_text(encoding="utf-8") for p in sorted(run_dir.glob("*.json*")))
    for marker in (
        "other", "unmapped", "enum", "region", "note", "zoom", " prose", "key", "advice",
        "suggested", "controller-reason", "final", "node", "template", "model", "action",
        "check", "run", "config", "code", "image",
    ):  # fmt: skip
        assert f"{MARK}{marker}" in logs or f"{MARK}-{marker}" in logs, marker


@pytest.mark.xfail(strict=True, reason=PENDING)
@pytest.mark.parametrize("form", [(), ("--json",)], ids=["text", "json"])
def test_errors_name_no_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    missing = tmp_path / f"{MARK}missing"
    code, output = _main(capsys, str(missing), *form)

    assert code == 2
    assert "run" in output and MARK not in output and str(tmp_path) not in output


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_a_vocabulary_that_is_not_the_run_s_is_refused(
    run_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = REPO_ROOT / "tests" / "fixtures" / "vocab" / "validator.yaml"
    code, output = _main(capsys, str(run_dir), "--vocab", str(other))

    assert code == 2 and "vocabulary" in output
    assert _leaks(output, run_dir) == []


# -- what the report counts ------------------------------------------------------------------


def _failures(report: dict[str, Any], level: str, node: str) -> dict[tuple[str, Any], int]:
    return {
        (row["reason"], row["field"]): row["count"]
        for row in report["parse_failures"]
        if row["level"] == level and row["node"] == node
    }


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_failed_calls_are_counted_by_reason_and_template(report: dict[str, Any]) -> None:
    rows = {
        (row["template"], row["reason"], row["field"]): row["count"]
        for row in report["parse_failures"]
        if row["level"] == "call"
    }

    assert rows[("assess_region:heart", "not_json", None)] == 1
    assert rows[("assess_region:heart:strict", "empty_reply", None)] == 1
    assert rows[("assess_region:pleura", "missing_key", "findings")] == 1
    assert rows[("assess_region:pleura:strict", "refusal", None)] == 1


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_dropped_items_are_counted_by_reason_and_field(report: dict[str, Any]) -> None:
    assert _failures(report, "item", "assess_lung_right") == {
        ("concept_unmapped", "concept"): 1,
        ("invalid_enum", "assertion"): 1,
        ("missing_key", "zone"): 1,
        ("wrong_type", "side"): 1,
        ("invalid_enum", "region"): 1,
        ("unexpected_key", None): 1,
    }


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_enum_fields_are_counted_per_node_and_concept(report: dict[str, Any]) -> None:
    rows = {
        (row["node"], row["concept"], row["field"], row["value"]): row["count"]
        for row in report["enums"]
    }

    assert rows[("assess_lung_right", "CONSOLIDATION", "assertion", "indeterminate")] == 1
    assert rows[("assess_lung_right", "CONSOLIDATION", "zone", "lower")] == 1
    assert rows[("assess_lung_right", "OTHER", "assertion", "present_probable")] == 1
    assert rows[("assess_lung_right", "CONSOLIDATION", "answer", "absent")] == 2  # both studies
    assert rows[("zoom_consolidation_right", "CONSOLIDATION", "assertion", "present_definite")] == 1


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_decisions_count_actions_guidance_and_unlisted_values(report: dict[str, Any]) -> None:
    rows = {row["node"]: row for row in report["decisions"]}
    lung = rows["decide_lung_right"]

    assert lung["visits"] == 2
    assert lung["guidance_calls"] == 1  # only the visit that offered the zoom asks
    assert lung["chosen"] == {"zoom_consolidation_right": 1, "proceed": 1}
    assert lung["suggested"] == {"(not admissible)": 1, "(none)": 1}
    # the edited first decision: its chosen action is no admissible one
    first = report["decisions"][0]["node"]
    assert "(not admissible)" in rows[first]["chosen"]


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_unknown_node_and_unlisted_template_are_named_as_such(report: dict[str, Any]) -> None:
    keys = {(row["node"], row["template"]) for row in report["calls"]}

    assert ("(unknown node)", "(unlisted template)") in keys


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_other_rate_unmapped_and_final_check_failures(report: dict[str, Any]) -> None:
    assert report["other"]["other"] >= 1 and report["other"]["entries"] >= report["other"]["other"]
    assert report["concept_unmapped"]["assess_lung_right"] == 1
    assert report["final_check_failed"]["by_check"] == {"traceability": 1, "(unknown check)": 1}
    assert report["final_check_failed"]["studies"] == 1


@pytest.mark.xfail(strict=True, reason=PENDING)
def test_timing_and_call_counts(report: dict[str, Any]) -> None:
    run = report["run"]
    assert (run["studies"], run["arm"], run["split"]) == (2, "D", "pilot")
    assert run["calls"] == sum(row["calls"] for row in report["calls"])
    heart = next(r for r in report["calls"] if r["template"] == "assess_region:heart")
    assert heart["status"]["parse_fail"] == 1 and heart["status"]["ok"] == 1
    assert report["timing"]["study_wall_clock_s"]["n"] == 2
    assert set(report["timing"]["latency_s"]) == {"n", "mean", "median", "p95", "max"}
