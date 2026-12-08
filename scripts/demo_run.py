"""SIMULATED demo run of the seed graph `seed-v0-draft` on scripted backends (spec §14 M3;
decisions 0007 amendment, 0011, 0012).

    uv run python scripts/demo_run.py [--out runs] [--code-version <id>]

Runs five scripted studies through the seed graph and writes `runs/demo-<timestamp>/`
(gitignored, never committed): JSONL run logs, summary.md / summary.json, the rendered seed
graph, one trace overlay per study, each final report as text, and a README.md.

The model outputs are scripted and the call cap is a DEMO-ONLY value on an in-memory copy of
the graph. The run demonstrates the procedure and the logging; it produces no results and
uses no real images or models. The registered graph is never modified or frozen.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chestxpg.backends.scripted import (
    ScriptedClassifier,
    ScriptedController,
    ScriptedGuidance,
    ScriptedTextLLM,
    ScriptedVLM,
)
from chestxpg.data import TEST_HASH_KEY, study_hash
from chestxpg.enums import Arm, Split
from chestxpg.executor import ExecutorConfig, StudyInput, execute
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    standard_runners,
)
from chestxpg.executor.scripted import make_backends
from chestxpg.graph import Graph
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.tracing import (
    BACKEND_KIND,
    BackendKind,
    JsonlTracer,
    RunManifest,
    load_run,
    summarize,
    utc_now,
)
from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST, load_template_ids, validate
from chestxpg.viz import render
from chestxpg.vocab import Vocabulary, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
VOCAB_PATH = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
GRAPH_ID = "seed-v0-draft"

# DEMO-ONLY call cap: the seed's B5 worst case (decision 0012). The real cap is set from P0
# (spec §3.1); this value is applied to an in-memory copy only and never registered.
DEMO_MAX_CALLS = 28  # 33 before spec v0.7.3 W-1, 30 before FINAL_CHECK and 29 before
# VERIFY_EVIDENCE lost its model call
DEMO_RESERVED_FOR_GUARANTEED = 14  # the executor's reserve at START (decision 0012)

Clock = Callable[[], str]

QUALITY = {
    "projection": "PA",
    "rotation": "none",
    "inspiration": "adequate",
    "penetration": "adequate",
    "affected_regions": [],
}


def _finding(
    region: str, concept: str, assertion: str, side: str = "n/a", zone: str = "n/a"
) -> dict[str, Any]:
    return {
        "region": region,
        "concept": concept,
        "assertion": assertion,
        "side": side,
        "zone": zone,
    }


def _yes_no(region: str, concept: str, answer: str = "absent") -> dict[str, Any]:
    return {"region": region, "concept": concept, "answer": answer}


@dataclass(frozen=True)
class Scenario:
    """One scripted study: region replies overriding the normal ones, zoom replies by
    template ID, guidance texts, controller actions and classifier probabilities."""

    name: str
    reads: dict[str, Any] = field(default_factory=dict)
    zooms: dict[str, Any] = field(default_factory=dict)
    guidance: tuple[str, ...] = ("Suggested action: none",)
    controller: tuple[str | None, ...] = ("proceed",)
    probabilities: dict[str, float] = field(default_factory=dict)

    @property
    def study_id(self) -> str:
        return study_hash(self.name, TEST_HASH_KEY)


# The five seed scenarios of the seed end-to-end tests (decision 0012).
SCENARIOS = [
    Scenario(name="normal"),
    Scenario(
        name="effusion-left-indeterminate",
        reads={
            "pleura": {
                "findings": [_finding("pleura", "PLEURAL_EFFUSION", "indeterminate", "left")],
                "yes_no": [_yes_no("pleura", "PNEUMOTHORAX")],
            }
        },
        zooms={"zoom:PLEURAL_EFFUSION": {"assertion": "present_definite", "side": "left"}},
    ),
    Scenario(
        name="pneumothorax-side-unspecified",
        reads={
            "pleura": {
                "findings": [_finding("pleura", "PNEUMOTHORAX", "indeterminate")],
                "yes_no": [
                    _yes_no("pleura", "PLEURAL_EFFUSION"),
                    _yes_no("pleura", "PNEUMOTHORAX", "indeterminate"),
                ],
            }
        },
        zooms={"zoom:PNEUMOTHORAX": {"assertion": "absent"}},
    ),
    Scenario(
        name="consolidation-right-indeterminate",
        reads={
            "lung_right": {
                "findings": [_finding("lung_right", "CONSOLIDATION", "indeterminate", "right")],
                "yes_no": [
                    _yes_no("lung_right", "CONSOLIDATION", "indeterminate"),
                    _yes_no("lung_right", "PNEUMOTHORAX"),
                ],
            }
        },
        zooms={"zoom:CONSOLIDATION": {"assertion": "present_definite", "side": "right"}},
        guidance=("Re-read on the crop.\nSuggested action: zoom_consolidation_right",),
        controller=("zoom_consolidation_right",),
    ),
    Scenario(
        name="cardiomegaly-probable",
        reads={
            "heart": {
                "findings": [_finding("heart", "CARDIOMEGALY", "present_probable")],
                "yes_no": [_yes_no("heart", "CARDIOMEGALY", "present_probable")],
            }
        },
        guidance=("Suggested action: second_read_heart",),
        controller=("second_read_heart",),
        probabilities={"Cardiomegaly": 0.8},
    ),
]

# Showcase-only scenarios (decision 0013 amendment 2026-12-09): not seed scenarios, so the
# seed corpus above stays five studies. "multiple-findings" scripts three findings so its
# report shows each sentence form: definite, probable and possible, with side and zone. Its
# reads follow the NIH labels of the radiograph it is shown with (atelectasis, effusion,
# pneumothorax; the pneumothorax side and zone from the dataset's radiologist box); the
# effusion side and the atelectasis side and zone were chosen by eye, not by a clinician.
SHOWCASE_SCENARIOS = [
    Scenario(
        name="multiple-findings",
        reads={
            "lung_left": {
                "findings": [
                    _finding("lung_left", "ATELECTASIS", "indeterminate", "left", "lower")
                ],
                "yes_no": [
                    _yes_no("lung_left", "CONSOLIDATION"),
                    _yes_no("lung_left", "PNEUMOTHORAX", "present_definite"),
                ],
            },
            "pleura": {
                "findings": [
                    _finding("pleura", "PNEUMOTHORAX", "present_definite", "left", "upper"),
                    _finding("pleura", "PLEURAL_EFFUSION", "present_probable", "left"),
                ],
                "yes_no": [
                    _yes_no("pleura", "PLEURAL_EFFUSION", "present_probable"),
                    _yes_no("pleura", "PNEUMOTHORAX", "present_definite"),
                ],
            },
        },
    ),
]

RUN_README = """# Demo run {run_id}

**SIMULATED RUN.** Every model output in this run is scripted (scripted backends,
`backend_kind: scripted` in `manifest.json`), and the call cap is a demo-only value
({cap} calls, the seed graph's worst case) applied to an in-memory copy of the graph.

This run demonstrates the procedure and the logging. It does **not** produce results:
no real images, no real models and no data were used. Nothing in this directory may be
reported or read as a finding, a measure of performance or evidence about the method.

- Graph: `{graph_id}` (registered draft, sha256 `{graph_sha256}`; not modified, not frozen)
- Studies: {n} scripted scenarios, study IDs are the HMAC-SHA256 of the scenario name with the
  public test key
- Code version: `{code_version}`

| File | Content |
|---|---|
| `manifest.json`, `*.jsonl` (calls, studies, decisions, steps) | run logs (decisions 0011, 0013) |
| `summary.md`, `summary.json` | process measures (SIMULATED) |
| `{graph_id}.md` | the seed graph rendered |
| `trace-<scenario>.md` | one study's path overlaid on the graph |
| `report-<scenario>.txt` | one study's final report text |

| Scenario | Study ID |
|---|---|
{scenario_rows}
"""


def git_code_version() -> str:
    """`git describe --always --dirty` of the repository, or "unknown"."""
    try:
        result = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def _dir_stamp(timestamp: str) -> str:
    """A UTC ISO 8601 timestamp as a file-name-safe stamp: 2026-10-20T00:00:00.000Z ->
    20261020T000000Z."""
    return re.sub(r"[^0-9T]", "", timestamp[:19]) + "Z"


def demo_graph(graph: Graph) -> Graph:
    """The in-memory DEMO-ONLY copy with an integer cap."""
    budget = graph.budget.model_copy(
        update={
            "max_calls": DEMO_MAX_CALLS,
            "reserved_for_guaranteed": DEMO_RESERVED_FOR_GUARANTEED,
        }
    )
    return graph.model_copy(update={"budget": budget})


def _normal_reads(vocabulary: Vocabulary) -> dict[str, Any]:
    return {
        region: {
            "findings": [],
            "yes_no": [_yes_no(region, c) for c in vocabulary.question_set(region).yes_no_concepts],
        }
        for region in vocabulary.region_ids()
    }


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def run_demo(
    out_root: Path = REPO_ROOT / "runs",
    *,
    clock: Clock | None = None,
    timer: Callable[[], float] = time.monotonic,
    code_version: str | None = None,
    registry_dir: Path = REPO_ROOT / DEFAULT_REGISTRY_DIR,
    scenarios: Sequence[Scenario] = SCENARIOS,
) -> Path:
    """Run the scenarios (the five seed scenarios by default) and write the run directory;
    returns its path. `clock` stamps the logs; `timer` is the executor's clock (timeout and
    per-study wall-clock time), so a fixed pair of both gives byte-identical runs."""
    clock = clock or utc_now
    code_version = code_version if code_version is not None else git_code_version()
    vocabulary = load_vocabulary(VOCAB_PATH)
    registry = GraphRegistry(registry_dir)
    registered_sha = registry.entry(GRAPH_ID).sha256
    graph = registry.get(GRAPH_ID)
    demo = demo_graph(graph)
    table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, vocabulary)
    result = validate(
        demo,
        vocabulary,
        load_template_ids(REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST),
        classifier_concepts={row.concept for row in table.values()},
    )
    if not result.ok:
        raise RuntimeError(f"demo graph is not valid: {[f.message for f in result.failed]}")
    runners = standard_runners(vocabulary, RunnerConfig(classifier_table=table))

    run_id = f"demo-{_dir_stamp(clock())}"
    run_dir = out_root / run_id
    manifest = RunManifest.for_run(
        run_id=run_id,
        arm=Arm.D,
        split=Split.DEV,
        graph=demo,
        vocabulary=vocabulary,
        config={
            BACKEND_KIND: BackendKind.SCRIPTED.value,
            "demo_max_calls": DEMO_MAX_CALLS,
            "demo_reserved_for_guaranteed": DEMO_RESERVED_FOR_GUARANTEED,
            "registered_graph_sha256": registered_sha,
        },
        code_version=code_version,
    )
    normal = _normal_reads(vocabulary)
    reports: dict[str, str] = {}
    with JsonlTracer(run_dir, manifest=manifest, clock=clock) as tracer:
        for scenario in scenarios:
            scripts: dict[str, list[Any]] = {"quality_v1": [QUALITY]}
            for region, read in {**normal, **scenario.reads}.items():
                scripts[f"assess_region:{region}"] = [read]
            for template, reply in scenario.zooms.items():
                scripts[template] = [reply]
            backends = make_backends(
                ScriptedGuidance(list(scenario.guidance)),
                ScriptedController(list(scenario.controller)),
                vlm=ScriptedVLM(scripts),
                text_llm=ScriptedTextLLM(),  # the reviews; the report is rendered in code
                classifier=ScriptedClassifier(scenario.probabilities),
            )
            state = execute(
                demo,
                StudyInput(
                    study_id=scenario.study_id, split=Split.DEV, arm=Arm.D, image_ref="none"
                ),
                vocabulary=vocabulary,
                backends=backends,
                tracer=tracer,
                runners=runners,
                config=ExecutorConfig(run_id=run_id, clock=timer),
            )
            reports[scenario.name] = "" if state.report is None else state.report.text

    summarize(run_dir, vocabulary=vocabulary)
    run = load_run(run_dir)
    _write(run_dir / f"{GRAPH_ID}.md", render(graph, "markdown"))
    studies = {s.study_hash: s for s in run.studies}
    for scenario in scenarios:
        _write(
            run_dir / f"trace-{scenario.name}.md",
            render(demo, "markdown", trace=studies[scenario.study_id], trace_calls=run.calls),
        )
        _write(run_dir / f"report-{scenario.name}.txt", reports[scenario.name] + "\n")
    _write(
        run_dir / "README.md",
        RUN_README.format(
            run_id=run_id,
            cap=DEMO_MAX_CALLS,
            graph_id=GRAPH_ID,
            graph_sha256=registered_sha,
            n=len(scenarios),
            code_version=code_version,
            scenario_rows="\n".join(f"| {s.name} | `{s.study_id}` |" for s in scenarios),
        ),
    )
    if not registry.verify(GRAPH_ID) or registry.entry(GRAPH_ID).sha256 != registered_sha:
        raise RuntimeError("the registered seed graph changed during the demo run")
    return run_dir


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "runs", help="runs directory")
    parser.add_argument(
        "--code-version",
        default=None,
        help="code version for the manifest (default: git describe --always --dirty)",
    )
    args = parser.parse_args(argv)
    run_dir = run_demo(args.out, code_version=args.code_version)
    print(f"SIMULATED demo run written to {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
