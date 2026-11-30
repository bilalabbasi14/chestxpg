"""Run P0: arm A and the seed graph (arm D) on the studies of a split manifest (spec v0.7 §9.1,
§14 M2; decision 0018).

    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/run_pilot.py \\
        --manifest-dir <dir> --jpg-dir <dir> --config <models.yaml> --out <dir> \\
        [--max-calls 29] [--split PILOT] [--limit N] [--arms D,A] [--templates <set>]

    ... --determinism <an earlier arm-D run directory> [--studies <file>] [--limit N]
    ... [--quality-flags advisory|hedge]
    ... --split POOL --sample p2 [--null-edit N] [--guided-of <an arm-D run of the sample>]

What it runs:
- the studies of one split manifest from scripts/prepare_data.py (`manifest_<split>.csv`), in
  manifest order, the first --limit of them (default: all), after skipping the first --offset
  (default: none; not with --determinism);
- arm D: the frozen seed graph `seed-v1` (spec §14 M3; decision 0012 amendment 2026-11-24),
  with its own integer call cap (29); --max-calls, if given, must equal it. A draft seed would
  run on an in-memory copy with the cap --max-calls, at least its B5 worst case (28 calls);
- arm A: the single pass;
- with the template set frozen at M3 (config/templates/frozen.yaml: V8 on templates-v0.1)
  unless --templates names another; the frozen set is refused if its hash is not the pin's, and
  the manifests record `templates_frozen`; the smoke tests' placeholder set is refused;
- with QUALITY_CHECK's region flags advisory unless --quality-flags hedge: each flag is logged
  `quality_flag_not_applied` and none is applied, until a quality prompt works on PILOT data
  (decision 0010 amendment 2026-11-20). The manifests record `quality_flags`;
- with the OTHER placeholder words of config/other_text.yaml: arm D drops an OTHER item whose
  whole text is one of them (decision 0010 amendment 2026-11-24). The manifests record
  `other_placeholders`, and a determinism rerun must use the same words.

P2 (gate noise; researcher decision 2026-11-25, P2-design): --sample <name> runs the POOL draw
`manifest_<name>.csv` instead of the whole POOL; --null-edit N runs the seed with null edit N of
config/p2/null_edits.yaml (one edge's guidance and pitfalls reworded, in memory, validated, as
graph `<seed>-null<N>`); --guided-of <run> runs only the studies whose arm-D run made a guidance
call. The edited text is read only by guidance calls, so the other studies' outputs are the
earlier run's, unchanged (determinism, decision 0018).

Splits: PILOT (the default) and POOL. CONFIRM and TEST are refused: this is the pilot runner,
and runs on those splits come only after pre-registration, with the researchers (spec v0.8
R-1a; §6 step 1).

Data: the manifest directory and the MIMIC-CXR-JPG directory come from the arguments or
CHESTXPG_MANIFEST_DIR and CHESTXPG_JPG_DIR, and the study-hash key from CHESTXPG_HASH_KEY or the
git-ignored file .chestxpg-hash-key, as for prepare_data.py. Every manifest hash is checked
against the key before any image is read. The logs know a study only by that keyed hash, and
an image only by the hash of its file.

Output: the run logs, which hold raw model outputs about credentialed images, go to --out,
which must be outside the repository. The script prints counts and timings only: never report
text, IDs, hashes or paths.

--determinism (spec v0.7 §6 step 3): reruns arm D on studies of an earlier arm-D run of this
script, with the same setup (graph and cap, vocabulary, template set, models, split; checked
against that run's manifest before anything runs). The studies are those listed in --studies
(one study hash per line), else the earlier run's first --limit studies, else all of them. The
rerun's logs go next to the others, and the script prints only the share of studies whose
final report, evidence and calls are identical by hash (`tracing.fingerprints`).
"""

import argparse
import os
import re
import statistics
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from chestxpg.arms import (
    AgentBackends,
    AgentManifest,
    AgentRules,
    AgentStudy,
    AgentTracer,
    SinglePassManifest,
    SinglePassStudy,
    SinglePassTracer,
    load_agent_run,
    load_single_pass_run,
    run_agent,
    run_single_pass,
)
from chestxpg.data import DataFileError, load_hash_key
from chestxpg.data.hashing import HASH_KEY_FILE, file_sha256, study_hash
from chestxpg.data.outputs import MANIFEST_FILES
from chestxpg.data.references import ManifestRow, read_manifest
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.evolution import guard_graph
from chestxpg.executor import (
    ExecutorConfig,
    StudyInput,
    asserts_finding,
    execute,
    finding_terms,
    suggested_action,
)
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    DEFAULT_OTHER_TEXT,
    OTHER_PLACEHOLDERS_KEY,
    QualityFlagUse,
    RunnerConfig,
    load_classifier_table,
    load_other_placeholders,
    recorded_placeholders,
    standard_runners,
)
from chestxpg.graph import Graph, GraphFileError, load_graph
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry, GraphStatus
from chestxpg.models import (
    BackendsConfig,
    BackendUnavailable,
    ImageStore,
    ModelConfigError,
    TemplateError,
    TemplateSet,
    build_backends,
    load_template_set,
)
from chestxpg.tracing import (
    BACKEND_KIND,
    JsonlTracer,
    RunLog,
    RunLogError,
    RunManifest,
    identical_studies,
    load_run,
    study_fingerprints,
    utc_now,
)
from chestxpg.validation import (
    DEFAULT_TEMPLATE_MANIFEST,
    INPUT_CROP_SIDES,
    load_template_ids,
    validate,
    worst_case_calls,
)
from chestxpg.vocab import Vocabulary, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
FROZEN_PIN = REPO_ROOT / "config" / "templates" / "frozen.yaml"
NULL_EDITS = REPO_ROOT / "config" / "p2" / "null_edits.yaml"  # P2-design
FROZEN_TEMPLATES_KEY = "templates_frozen"
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
REGISTRY_DIR = REPO_ROOT / DEFAULT_REGISTRY_DIR
TEMPLATE_MANIFEST = REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST
CLASSIFIER_TABLE = REPO_ROOT / DEFAULT_CLASSIFIER_TABLE
OTHER_TEXT = REPO_ROOT / DEFAULT_OTHER_TEXT
SEED_GRAPH_ID = "seed-v1"
MANIFEST_DIR_VARIABLE = "CHESTXPG_MANIFEST_DIR"
JPG_DIR_VARIABLE = "CHESTXPG_JPG_DIR"
RUNNABLE_SPLITS = (Split.PILOT, Split.POOL)
FROZEN_ONLY_SPLITS = (Split.CONFIRM, Split.TEST)
ARMS = ("D", "A", "B")
DEFAULT_ARMS = ("D", "A")  # arm B runs when named
# Arm B, the no-graph agent (decision 0021): its own template set, and its cap. Spec §9.3 sets
# it to arm D's mean realised calls on PILOT (8.92) so that realised calls match; with arm B's
# 3-call steps a cap of 9 allows at most 8 calls, so the cap is 11 (three tools), researcher
# decision 2026-11-25 (M4-B-cap; a departure from §9.3 rule 1 as written, recorded for v0.8.1)
# its template set is pinned once frozen (M4; config/templates/frozen_arm_b.yaml)
AGENT_PIN = REPO_ROOT / "config" / "templates" / "frozen_arm_b.yaml"
AGENT_MAX_CALLS = 11
HASH_SCHEME = "hmac-sha256"
QUALITY_FLAGS = "quality_flags"  # manifest config key: arm D's QualityFlagUse
# The model fields a determinism rerun must share with the earlier run.
SETUP_MODEL_FIELDS = ("family", "model_id", "revision", "dtype", "quantisation", "max_new_tokens")


# Built from the configuration, and the logs' clock; replaced in tests.
def _model_backends(
    config: BackendsConfig, templates: TemplateSet, images: ImageStore, vocabulary: Vocabulary
) -> Any:
    """The real backends, with the classifier table checked against the classifier's labels."""
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    return build_backends(config, templates, images, vocabulary, classifier_table=table)


BACKEND_FACTORY: Callable[[BackendsConfig, TemplateSet, ImageStore, Vocabulary], Any] = (
    _model_backends
)
CLOCK: Callable[[], str] = utc_now


class Refused(Exception):
    """The run cannot start; the message names no value from the data."""


def _arms(value: str) -> tuple[str, ...]:
    names = {name.strip().upper() for name in value.split(",") if name.strip()}
    if not names or names - set(ARMS):
        raise argparse.ArgumentTypeError(f"choose from {', '.join(ARMS)}")
    return tuple(arm for arm in ARMS if arm in names)


def _nonnegative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return number


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run P0: arm A and the seed graph on a split.")
    parser.add_argument(
        "--manifest-dir",
        type=Path,
        help=f"holds the split manifests; default: ${MANIFEST_DIR_VARIABLE}",
    )
    parser.add_argument(
        "--jpg-dir",
        type=Path,
        help=f"MIMIC-CXR-JPG, the images' root; default: ${JPG_DIR_VARIABLE}",
    )
    parser.add_argument("--config", type=Path, required=True, help="the models configuration")
    parser.add_argument("--out", type=Path, required=True, help="where the run logs go")
    parser.add_argument(
        "--max-calls",
        type=_positive,
        help="the seed's integer call cap; a frozen seed's own (29) when not given, and it "
        "must equal it",
    )
    parser.add_argument("--split", default="PILOT", help="PILOT (default) or POOL")
    parser.add_argument("--limit", type=_positive, help="run the first N studies only")
    parser.add_argument(
        "--offset", type=_nonnegative, help="skip the first N studies (before --limit)"
    )
    parser.add_argument("--arms", type=_arms, help="any of D, A and B (default: D,A)")
    parser.add_argument("--sample", help="a POOL draw's name: run manifest_<name>.csv")
    parser.add_argument("--null-edit", type=_positive, help="P2: run with null edit N")
    parser.add_argument(
        "--guided-of", type=Path, help="P2: only the studies this arm-D run called guidance in"
    )
    parser.add_argument(
        "--candidate", type=Path, help="the refiner dry run: run this child of the seed (PILOT)"
    )
    parser.add_argument(
        "--templates", type=Path, help="a template set; default: the set frozen at M3"
    )
    parser.add_argument(
        "--quality-flags",
        type=QualityFlagUse,
        choices=list(QualityFlagUse),
        # DRAFT(spec§3.2): advisory until a quality prompt works on PILOT data (decision 0010
        # amendment 2026-11-20); hedge applies the flags as the spec has them
        default=QualityFlagUse.ADVISORY,
        help="what arm D's quality flags do: advisory (default: logged, not applied) or hedge",
    )
    parser.add_argument(
        "--determinism", type=Path, help="rerun studies of this earlier arm-D run, and compare"
    )
    parser.add_argument("--studies", type=Path, help="with --determinism: study hashes to rerun")
    return parser


def git_code_version() -> str:
    """`git describe --always --dirty` of the repository, or "unknown"."""
    try:
        done = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return done.stdout.strip() or "unknown"


def _stamp() -> str:
    return re.sub(r"[^0-9T]", "", CLOCK()[:19]) + "Z"


# ---------------------------------------------------------------------------
# what to run
# ---------------------------------------------------------------------------


def _split(value: str) -> Split:
    try:
        split = Split(value.upper())
    except ValueError:
        raise Refused(f"--split: {value!r} is not a split; choose PILOT or POOL") from None
    if split in FROZEN_ONLY_SPLITS:
        raise Refused(
            f"--split {split.value}: the pilot runner never runs CONFIRM or TEST; those runs "
            "come only after pre-registration (spec v0.8 R-1a; §6 step 1)"
        )
    if split not in RUNNABLE_SPLITS:
        raise Refused(f"--split {split.value}: no manifest; choose PILOT or POOL")
    return split


def _directory(given: Path | None, flag: str, variable: str) -> Path:
    value = given or os.environ.get(variable)
    if not value:
        raise Refused(f"give {flag} or set {variable}")
    return Path(value)


def _manifest(
    manifest_dir: Path, split: Split, hash_key: bytes, sample: str | None = None
) -> tuple[Path, list[ManifestRow]]:
    """The split's manifest (or a POOL draw's) and its rows, every hash checked against the key."""
    if sample is not None:
        if split is not Split.POOL or not sample.isidentifier():
            raise Refused("--sample names a POOL draw: give --split POOL and a plain name")
        path = manifest_dir / f"manifest_{sample}.csv"
    else:
        path = manifest_dir / MANIFEST_FILES[split.value.lower()]
    rows = read_manifest(path)
    for line, row in enumerate(rows, start=2):
        if study_hash(row.study_id, hash_key) != row.study_hash:
            raise Refused(f"{path.name}: line {line}: the study hash does not match the key")
    return path, rows


def _rerun_hashes(earlier: RunLog, studies: Path | None, limit: int | None) -> list[str]:
    ran = [s.study_hash for s in earlier.studies]
    if studies is None:
        return ran[:limit]
    try:
        listed = [h.strip() for h in studies.read_text(encoding="utf-8").splitlines()]
    except (OSError, UnicodeDecodeError):
        raise Refused("--studies cannot be read") from None
    wanted = [h for h in listed if h]
    if not wanted:
        raise Refused("--studies lists no study")
    if set(wanted) - set(ran):
        raise Refused("--studies lists a study that is not in the earlier run")
    return wanted[:limit]


def _images(jpg_dir: Path, rows: Sequence[ManifestRow], manifest: list[ManifestRow]) -> ImageStore:
    lines = {row.study_hash: line for line, row in enumerate(manifest, start=2)}
    files = []
    for row in rows:
        path = jpg_dir / row.image_path
        if not path.is_file():
            raise Refused(
                f"the image of the study at manifest line {lines[row.study_hash]} is missing"
            )
        files.append(path)
    return ImageStore.from_files(files)


def _seed(cap: int | None, vocabulary: Vocabulary) -> Graph:
    registry = GraphRegistry(REGISTRY_DIR)
    seed = registry.get(SEED_GRAPH_ID)
    own = seed.budget.max_calls if isinstance(seed.budget.max_calls, int) else None
    if registry.entry(SEED_GRAPH_ID).status is GraphStatus.FROZEN:
        if cap is not None and cap != own:
            raise Refused(f"--max-calls {cap}: the frozen seed {SEED_GRAPH_ID} has the cap {own}")
        cap = own
    if cap is None:
        raise Refused(f"the draft seed {SEED_GRAPH_ID} has no integer cap: give --max-calls")
    capped = seed.model_copy(update={"budget": seed.budget.model_copy(update={"max_calls": cap})})
    worst = worst_case_calls(capped)
    if worst is None or cap < worst:
        raise Refused(f"--max-calls {cap} is below the seed's worst case, {worst} calls")
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    result = validate(
        capped,
        vocabulary,
        load_template_ids(TEMPLATE_MANIFEST),
        classifier_concepts={row.concept for row in table.values()},
    )
    if not result.ok:
        failed = sorted({f.check.value for f in result.failed})
        raise Refused(f"the seed graph with this cap fails {', '.join(failed)}")
    return capped


def _guided_studies(run_dir: Path) -> set[str]:
    """The studies in which an arm-D run made at least one guidance call."""
    try:
        run = load_run(run_dir)
    except RunLogError:
        raise Refused("--guided-of: not a run log of this script") from None
    if run.manifest.arm is not Arm.D:
        raise Refused("--guided-of: not an arm-D run")
    return {d.study_hash for d in run.decisions if d.guidance_input_hash is not None}


def _null_edit(graph: Graph, number: int, vocabulary: Vocabulary) -> Graph:
    """The seed with null edit `number` (1-based) of `NULL_EDITS`: one edge's guidance and
    pitfalls replaced, a new ID, validated (B8 lints the new text)."""
    data = yaml.safe_load(NULL_EDITS.read_text(encoding="utf-8"))
    edits = data["edits"]
    if not 1 <= number <= len(edits):
        raise Refused(f"--null-edit {number}: the file has {len(edits)} edits")
    where = data["edge"]
    edges = list(graph.edges)
    hits = [
        i for i, e in enumerate(edges) if (e.source, e.target) == (where["source"], where["target"])
    ]
    if len(hits) != 1:
        raise Refused("--null-edit: the edited edge is not in the seed exactly once")
    change = edits[number - 1]
    edges[hits[0]] = edges[hits[0]].model_copy(
        update={"guidance": change["guidance"], "pitfalls": change["pitfalls"]}
    )
    edited = graph.model_copy(
        update={
            "graph_id": f"{graph.graph_id}-null{number}",
            "parent_id": graph.graph_id,
            "edges": tuple(edges),
        }
    )
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    result = validate(
        edited,
        vocabulary,
        load_template_ids(TEMPLATE_MANIFEST),
        classifier_concepts={row.concept for row in table.values()},
    )
    if not result.ok:
        failed = sorted({f.check.value for f in result.failed})
        raise Refused(f"--null-edit {number}: the edited graph fails {', '.join(failed)}")
    return edited


def _candidate(seed: Graph, path: Path, vocabulary: Vocabulary) -> Graph:
    """A refiner dry-run candidate (decision 0024): a child of the seed that passes the
    never-editable guard and the validator."""
    try:
        candidate = load_graph(path)
    except GraphFileError as error:
        raise Refused(f"--candidate: the graph file does not load ({error.code})") from None
    if candidate.parent_id != seed.graph_id:
        raise Refused(f"--candidate: not a child of {seed.graph_id}")
    guarded = guard_graph(seed, candidate)
    if guarded:
        raise Refused("--candidate: " + ", ".join(f"{g.code} ({g.message})" for g in guarded))
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    result = validate(
        candidate,
        vocabulary,
        load_template_ids(TEMPLATE_MANIFEST),
        classifier_concepts={row.concept for row in table.values()},
    )
    if not result.ok:
        failed = sorted({f.check.value for f in result.failed})
        raise Refused(f"--candidate: the graph fails {', '.join(failed)}")
    return candidate


def _frozen_pin(path: Path | None = None) -> tuple[Path, str]:
    """A frozen template set's file and its pinned SHA-256: arm D's (decision 0020, M3) by
    default, arm B's with `AGENT_PIN` (decision 0021, M4)."""
    pin_file = path or FROZEN_PIN
    pin = yaml.safe_load(pin_file.read_text(encoding="utf-8"))
    return pin_file.parent / pin["set"], str(pin["sha256"])


def _agent_templates() -> TemplateSet:
    """Arm B's frozen set, refused if its files have changed."""
    path, sha = _frozen_pin(AGENT_PIN)
    templates = load_template_set(path)
    if templates.sha256 != sha:
        raise Refused("arm B's frozen template set has changed: the hash is not the pin's")
    return templates


def _templates(given: Path | None) -> tuple[TemplateSet, bool]:
    """The template set to run, and whether it is the frozen one (hash equal to the pin)."""
    frozen_path, frozen_sha = _frozen_pin()
    path = given or frozen_path
    templates = load_template_set(path)
    if path.resolve() == frozen_path.resolve() and templates.sha256 != frozen_sha:
        raise Refused("the frozen template set's files have changed: the hash is not the pin's")
    return templates, templates.sha256 == frozen_sha


def _setup(manifest: RunManifest) -> dict[str, Any]:
    """What a determinism rerun must share with the earlier run."""
    config = manifest.config
    models = {
        role: {k: v for k, v in described.items() if k in SETUP_MODEL_FIELDS}
        for role, described in (config.get("models") or {}).items()
    }
    return {
        "graph": manifest.graph_sha256,
        "vocabulary": manifest.vocabulary_sha256,
        "split": manifest.split,
        "max_calls": config.get("max_calls"),
        "templates": config.get("templates"),
        "models": models,
        # a run that recorded no mode predates it and applied its flags
        QUALITY_FLAGS: config.get(QUALITY_FLAGS, QualityFlagUse.HEDGE.value),
        # a run that recorded no words predates them and kept every placeholder OTHER text
        OTHER_PLACEHOLDERS_KEY: sorted(recorded_placeholders(config)),
    }


# ---------------------------------------------------------------------------
# running and reporting
# ---------------------------------------------------------------------------


def _run_graph(
    run_dir: Path,
    manifest: RunManifest,
    graph: Graph,
    vocabulary: Vocabulary,
    backends: Any,
    studies: Sequence[tuple[ManifestRow, str]],
) -> None:
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    use = QualityFlagUse(manifest.config[QUALITY_FLAGS])
    runner_config = RunnerConfig(
        classifier_table=table,
        quality_flags=use,
        other_placeholders=recorded_placeholders(manifest.config),
    )
    runners = standard_runners(vocabulary, runner_config)
    with JsonlTracer(run_dir, manifest=manifest, clock=CLOCK) as tracer:
        for row, image_ref in studies:
            execute(
                graph,
                StudyInput(
                    study_id=row.study_hash, split=manifest.split, arm=Arm.D, image_ref=image_ref
                ),
                vocabulary=vocabulary,
                backends=backends.executor_backends(),
                tracer=tracer,
                runners=runners,
                config=ExecutorConfig(run_id=manifest.run_id),
            )


def _timings(name: str, values: Sequence[float]) -> str:
    if not values:
        return f"  {name}: none"
    return (
        f"  {name}: mean {statistics.mean(values):.2f}, median {statistics.median(values):.2f}, "
        f"max {max(values):.2f}"
    )


def _calls_per_study(counts: Sequence[int]) -> str:
    return f"  calls per study: mean {statistics.mean(counts):.1f}, max {max(counts)}"


def _report_graph(run_dir: Path) -> None:
    run = load_run(run_dir)
    print(f"arm D (seed graph): studies {len(run.studies)}")
    failures = Counter(c.node_id for c in run.calls if c.status is Outcome.PARSE_FAIL)
    listed = ", ".join(f"{node} {n}" for node, n in sorted(failures.items())) or "none"
    print(f"  parse failures per node: {listed}")
    codes = Counter(f.code.value for s in run.studies for f in s.final_state.failures)
    print(
        "  failure records: " + (", ".join(f"{c} {n}" for c, n in sorted(codes.items())) or "none")
    )
    print(_calls_per_study([s.totals.calls for s in run.studies]))
    print(
        _timings(
            "seconds per call", [c.latency_s for c in run.calls if c.status is not Outcome.ERROR]
        )
    )


def _agent_rules(vocabulary: Vocabulary) -> AgentRules:
    """What arm B shares with arm D (decision 0021): the crops, the classifier thresholds, the
    advice cap and the advice checks."""
    terms = finding_terms(vocabulary)
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    return AgentRules(
        max_calls=AGENT_MAX_CALLS,
        crops={side: crop for crop, side in INPUT_CROP_SIDES.items()},
        thresholds={label: row.threshold for label, row in table.items()},
        advice_max_new_tokens=ExecutorConfig(run_id="arm-b").advice_max_new_tokens,
        asserts_finding=lambda advice: asserts_finding(advice, terms),
        suggested_action=suggested_action,
    )


def _report_agent(run_dir: Path) -> None:
    run = load_agent_run(run_dir)
    statuses = Counter(s.status for s in run.studies)
    tools = Counter(tool for s in run.studies for tool in s.tools)
    codes = Counter(code.value for s in run.studies for code in s.failures)
    print(
        f"arm B (no-graph agent): studies {len(run.studies)}, failed {statuses[Outcome.ERROR]}, "
        f"revised {sum(s.revised for s in run.studies)}"
    )
    print("  tools run: " + (", ".join(f"{t} {n}" for t, n in sorted(tools.items())) or "none"))
    print(f"  guidance calls: {sum(s.guidance_calls for s in run.studies)}")
    suggested = [s for s in run.steps if s.suggested is not None]
    followed = sum(s.suggested == s.chosen for s in suggested)
    discarded = sum(s.advice_discarded for s in run.steps)
    print(
        f"  steps {len(run.steps)}: suggested-action line {len(suggested)}, followed "
        f"{followed}, advice discarded {discarded}"
    )
    print(
        "  failure records: " + (", ".join(f"{c} {n}" for c, n in sorted(codes.items())) or "none")
    )
    print(_calls_per_study([s.totals.calls for s in run.studies]))
    print(
        _timings(
            "seconds per call", [c.latency_s for c in run.calls if c.status is not Outcome.ERROR]
        )
    )


def _report_single_pass(run_dir: Path) -> None:
    run = load_single_pass_run(run_dir)
    statuses = Counter(s.status for s in run.studies)
    print(
        f"arm A (single pass): studies {len(run.studies)}, refused {statuses[Outcome.REFUSED]}, "
        f"failed {statuses[Outcome.ERROR]}"
    )
    print(_calls_per_study([s.totals.calls for s in run.studies]))
    print(
        _timings(
            "seconds per call", [c.latency_s for c in run.calls if c.status is not Outcome.ERROR]
        )
    )


def run_arm(
    arm: str,
    out: Path,
    split: Split,
    graph: Graph,
    vocabulary: Vocabulary,
    backends: Any,
    studies: Sequence[tuple[ManifestRow, str]],
    run_config: dict[str, Any],
    code_version: str,
    *,
    run_id: str | None = None,
) -> Path:
    """Run one arm (D, A or B) on `studies` into `out/<run_id>` and print its counts; the run ID
    is `<split>-<arm>-<stamp>` unless given. Shared with scripts/run_test.py."""
    run_id = run_id or f"{split.value.lower()}-{arm}-{_stamp()}"
    run_dir = out / run_id
    if arm == "D":
        manifest = RunManifest.for_run(
            run_id=run_id,
            arm=Arm.D,
            split=split,
            graph=graph,
            vocabulary=vocabulary,
            config=run_config,
            code_version=code_version,
        )
        _run_graph(run_dir, manifest, graph, vocabulary, backends, studies)
        _report_graph(run_dir)
    elif arm == "A":
        single = SinglePassManifest(
            run_id=run_id, arm=Arm.A, split=split, config=run_config, code_version=code_version
        )
        with SinglePassTracer(run_dir, single, clock=CLOCK) as tracer:
            run_single_pass(
                [SinglePassStudy(study_id=row.study_hash, image_ref=ref) for row, ref in studies],
                backends.free_text,
                tracer,
            )
        _report_single_pass(run_dir)
    elif arm == "B":
        agent_templates = _agent_templates()
        agent_backends = (
            backends.with_templates(agent_templates)
            if hasattr(backends, "with_templates")
            else backends
        )
        agent_config = {
            **run_config,
            **(
                agent_backends.manifest_config()
                if hasattr(agent_backends, "manifest_config")
                else {}
            ),
            "max_calls": AGENT_MAX_CALLS,
            FROZEN_TEMPLATES_KEY: True,
        }
        agent = AgentManifest(
            run_id=run_id, arm=Arm.B, split=split, config=agent_config, code_version=code_version
        )
        with AgentTracer(run_dir, agent, clock=CLOCK) as tracer:
            run_agent(
                [AgentStudy(study_id=row.study_hash, image_ref=ref) for row, ref in studies],
                AgentBackends(
                    vlm=agent_backends.vlm,
                    free_text=agent_backends.free_text,
                    guidance=agent_backends.guidance,
                    controller=agent_backends.controller,
                    classifier=agent_backends.classifier,
                ),
                _agent_rules(vocabulary),
                tracer,
            )
        _report_agent(run_dir)
    else:
        raise Refused(f"unknown arm {arm!r}")
    return run_dir


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _main(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (DataFileError, ModelConfigError, TemplateError, BackendUnavailable) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _main(args: argparse.Namespace) -> int:
    out = args.out.resolve()
    if out.is_relative_to(REPO_ROOT.resolve()):
        raise Refused(
            "--out is inside the repository: the run logs derive from credentialed data, so "
            "give a directory outside it"
        )
    if args.studies is not None and args.determinism is None:
        raise Refused("--studies goes with --determinism")
    if args.determinism is not None and args.arms not in (None, ("D",)):
        raise Refused("--determinism reruns arm D only")
    if args.determinism is not None and args.offset is not None:
        raise Refused("--offset does not go with --determinism, which reruns the earlier studies")
    arms = ("D",) if args.determinism is not None else args.arms or DEFAULT_ARMS
    split = _split(args.split)
    manifest_dir = _directory(args.manifest_dir, "--manifest-dir", MANIFEST_DIR_VARIABLE)
    jpg_dir = _directory(args.jpg_dir, "--jpg-dir", JPG_DIR_VARIABLE)
    hash_key = load_hash_key(os.environ, REPO_ROOT / HASH_KEY_FILE)
    manifest_path, rows = _manifest(manifest_dir, split, hash_key, args.sample)
    if (args.null_edit is not None or args.guided_of is not None) and arms != ("D",):
        raise Refused("--null-edit and --guided-of run arm D only: give --arms D")
    if args.candidate is not None:
        if arms != ("D",):
            raise Refused("--candidate runs arm D only: give --arms D")
        if split is not Split.PILOT:
            raise Refused("--candidate runs on PILOT only (the refiner dry run, decision 0024)")
        if args.null_edit is not None:
            raise Refused("--candidate: not with --null-edit")

    earlier: RunLog | None = None
    if args.determinism is not None:
        try:
            earlier = load_run(args.determinism)
        except RunLogError:
            raise Refused("--determinism: not a run log of this script") from None
        if earlier.manifest.arm is not Arm.D:
            raise Refused("--determinism: the earlier run is not an arm-D run")
        by_hash = {row.study_hash: row for row in rows}
        wanted = _rerun_hashes(earlier, args.studies, args.limit)
        if set(wanted) - set(by_hash):
            raise Refused(
                f"--determinism: a study of the earlier run is not in {manifest_path.name}"
            )
        selected = [by_hash[h] for h in wanted]
    else:
        start = args.offset or 0
        if start >= len(rows):
            raise Refused(
                f"--offset {start} is past the {len(rows)} studies of {manifest_path.name}"
            )
        selected = rows[start : None if args.limit is None else start + args.limit]
    if args.guided_of is not None:
        guided = _guided_studies(args.guided_of)
        selected = [row for row in selected if row.study_hash in guided]
        if not selected:
            raise Refused("--guided-of: no selected study made a guidance call")

    vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
    graph = _seed(args.max_calls, vocabulary)
    if args.null_edit is not None:
        graph = _null_edit(graph, args.null_edit, vocabulary)
    if args.candidate is not None:
        graph = _candidate(graph, args.candidate, vocabulary)
    images = _images(jpg_dir, selected, rows)
    refs = [file_sha256(jpg_dir / row.image_path) for row in selected]
    config = BackendsConfig.from_file(args.config)
    templates, frozen = _templates(args.templates)
    backends = BACKEND_FACTORY(config, templates, images, vocabulary)

    run_config: dict[str, Any] = {
        BACKEND_KIND: backends.backend_kind,
        **backends.manifest_config(),
        "max_calls": graph.budget.max_calls,
        "sample": args.sample,
        "null_edit": (
            {"number": args.null_edit, "file_sha256": file_sha256(NULL_EDITS)}
            if args.null_edit is not None
            else None
        ),
        "guided_of": load_run(args.guided_of).manifest.run_id if args.guided_of else None,
        "candidate": (
            {"graph_id": graph.graph_id, "file_sha256": file_sha256(args.candidate)}
            if args.candidate is not None
            else None
        ),
        QUALITY_FLAGS: args.quality_flags.value,
        OTHER_PLACEHOLDERS_KEY: sorted(load_other_placeholders(OTHER_TEXT)),
        FROZEN_TEMPLATES_KEY: frozen,
        "data": {
            "manifest": manifest_path.name,
            "manifest_sha256": file_sha256(manifest_path),
            "studies": len(selected),
            "study_hash": HASH_SCHEME,
            # the studies skipped before the selection; absent when none was given
            **({"offset": args.offset} if args.offset is not None else {}),
        },
    }
    code_version = git_code_version()
    prefix = split.value.lower()
    studies = list(zip(selected, refs, strict=True))

    if earlier is not None:
        run_id = f"{prefix}-D-determinism-{_stamp()}"
        manifest = RunManifest.for_run(
            run_id=run_id,
            arm=Arm.D,
            split=split,
            graph=graph,
            vocabulary=vocabulary,
            config={**run_config, "determinism_of": earlier.manifest.run_id},
            code_version=code_version,
        )
        mine, theirs = _setup(manifest), _setup(earlier.manifest)
        differ = [name for name in mine if mine[name] != theirs[name]]
        if differ:
            raise Refused(
                f"--determinism: the earlier run used another setup ({', '.join(differ)})"
            )
        _run_graph(out / run_id, manifest, graph, vocabulary, backends, studies)
        same = identical_studies(
            study_fingerprints(earlier),
            study_fingerprints(load_run(out / run_id)),
            [row.study_hash for row in selected],
        )
        total = len(selected)
        print(f"determinism: {len(same)} of {total} studies identical ({len(same) / total:.3f})")
        return 0

    for arm in arms:
        run_arm(arm, out, split, graph, vocabulary, backends, studies, run_config, code_version)
    peak = backends.peak_gpu_memory_bytes()
    print(f"peak GPU memory: {f'{peak / 2**30:.2f} GiB' if peak else 'not available'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
