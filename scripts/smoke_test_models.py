"""Smoke-test the real models on public images (spec v0.7 §9.1, §12.1, §14 M2; decision 0016).

    UV_PROJECT_ENVIRONMENT=.venv-models uv sync --extra models
    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/smoke_test_models.py \\
        --images <folder of public, non-MIMIC .png/.jpg> --config <models.yaml> \\
        --out runs/smoke [--vlm <vlm.yaml>] [--arms D,A] \\
        [--templates <set> | --template-sets V0,V1,V2,V3,V4] [--ignore-quality-flags] \\
        [--limit N] [--show-output]

Runs the seed graph (arm D) and arm A on every image of the folder, with the models of the
configuration (see config/models.example.yaml) and, by default, the placeholder template set,
which is for smoke tests only; --templates config/templates/templates_v0.1.yaml runs the draft
set instead (decision 0017). Then prints the VLM's image processor class, per arm the parse
failures per node, the calls per study and the seconds per call, for arm D what the region
reads and zooms answered (per concept, the studies whose replies say present, indeterminate,
absent or nothing, next to what each study's final evidence kept; each zoom's answer), and the
peak GPU memory. It prints counts and timings
only: report text only with --show-output, each under its image's file name (its path in the
folder), in name order.

--template-sets V0,V1,V2,V3,V4 runs arm D once per named region-read variant (decision 0020), on
the same images and the same loaded models, then compares the sets. Arm A runs once, on the
first set (its template is the same in every variant). A result on public images is
diagnostic: it says which variants to carry into PILOT, where the wording is chosen (spec v0.7
§9.4), never which one is better.

--vlm <file> chooses the VLM for this run: the file's `vlm` section (the configuration's format,
nothing else in the file) replaces the configuration's, whose roles, text models and
classifier are kept. So another VLM, such as MedGemma-4B, runs the same template sets; give
each VLM its own --out folder.

--ignore-quality-flags is a SMOKE-ONLY diagnostic (decision 0020): QUALITY_CHECK runs and is
logged as usual, then its region flags are cleared, so no region read gets the quality note, the
verifier hedges nothing for quality and negatives may be written. It shows what the region
reads say on their own when a VLM flags regions whose quality it rates adequate. The manifest
records `quality_flags_ignored: true`; give such a run its own --out folder.

**Public images only.** The folder must not hold MIMIC-CXR or any credentialed data: the script
refuses a folder whose files are laid out like MIMIC-CXR or whose names mention it. Each image
is known by its file's SHA-256, which stands for its study ID. The run logs (raw model outputs)
go to --out: outside the repository, or under its git-ignored runs/.

The seed graph runs on an in-memory copy with a SMOKE-ONLY integer call cap. Both runs use the
SMOKE split, with `smoke_test: true` in their manifests, so the measures and the report export
refuse them unless asked (decision 0016). There is no second-read classifier yet: a placeholder
gives no probabilities.
"""

import argparse
import re
import statistics
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from chestxpg.arms import (
    SinglePassManifest,
    SinglePassStudy,
    SinglePassTracer,
    load_single_pass_run,
    run_single_pass,
)
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.executor import (
    ExecutorConfig,
    NodeContext,
    NodeRunner,
    NodeRunners,
    StudyInput,
    execute,
)
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    standard_runners,
)
from chestxpg.graph import Graph
from chestxpg.graph.models import NodeType
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.models import (
    TEMPLATE_SET_NAMES,
    BackendsConfig,
    BackendUnavailable,
    ImageStore,
    ModelConfigError,
    TemplateError,
    TemplateSet,
    build_backends,
    load_template_set,
    named_template_set,
)
from chestxpg.state.models import OTHER_CONCEPT_ID, State
from chestxpg.tracing import (
    BACKEND_KIND,
    SMOKE_TEST,
    BackendKind,
    ConceptOutcomes,
    JsonlTracer,
    ReadOutcomes,
    RunManifest,
    load_run,
    read_outcomes,
    utc_now,
)
from chestxpg.vocab import Vocabulary, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = REPO_ROOT / "config" / "templates"
DEFAULT_TEMPLATES = TEMPLATES_DIR / "smoke_placeholder.yaml"
DRAFT_TEMPLATES = TEMPLATES_DIR / "templates_v0.1.yaml"
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.2.yaml"
REGISTRY_DIR = REPO_ROOT / DEFAULT_REGISTRY_DIR
CLASSIFIER_TABLE = REPO_ROOT / DEFAULT_CLASSIFIER_TABLE
SEED_GRAPH_ID = "seed-v0-draft"
# SMOKE-ONLY: the seed's worst case (decision 0012) and its reserve at START, on an in-memory
# copy; the call cap itself is set from P0 (spec §3.1).
SMOKE_MAX_CALLS = 29  # 33 before spec v0.7.3 W-1, 30 before FINAL_CHECK lost its model call
SMOKE_RESERVED_FOR_GUARANTEED = 15
ARMS = ("D", "A")
VLM_SECTION = "vlm"  # the models configuration's section that --vlm replaces
QUALITY_FLAGS_IGNORED = "quality_flags_ignored"  # manifest config key, set by the option


# Built from the configuration; replaced by scripted backends in tests.
def _model_backends(
    config: BackendsConfig, templates: TemplateSet, images: ImageStore, vocabulary: Vocabulary
) -> Any:
    """The real backends, with the classifier table checked against the classifier's labels."""
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    return build_backends(config, templates, images, vocabulary, classifier_table=table)


BACKEND_FACTORY: Callable[[BackendsConfig, TemplateSet, ImageStore, Vocabulary], Any] = (
    _model_backends
)

_MIMIC_LAYOUT = re.compile(r"(^|/)p\d{2}/p\d{5,}/s\d{5,}(/|$)")


def _arms(value: str) -> tuple[str, ...]:
    names = {name.strip().upper() for name in value.split(",") if name.strip()}
    if not names or names - set(ARMS):
        raise argparse.ArgumentTypeError(f"choose from {', '.join(ARMS)}")
    return tuple(arm for arm in ARMS if arm in names)


def _set_names(value: str) -> list[str]:
    """The named template sets, in the order given; raises `TemplateError`."""
    names = list(dict.fromkeys(name.strip() for name in value.split(",") if name.strip()))
    if not names:
        raise TemplateError(f"--template-sets: give names from {', '.join(TEMPLATE_SET_NAMES)}")
    for name in names:
        named_template_set(name, TEMPLATES_DIR)  # an unknown name is an error
    return names


def _template_sets(args: argparse.Namespace) -> list[tuple[str | None, TemplateSet]]:
    """(name, set) per arm D run: the named sets, or the one --templates gives (no name)."""
    if args.template_sets is None:
        path = args.templates or DEFAULT_TEMPLATES
        return [(None, load_template_set(path, allow_placeholder=True))]
    return [
        (name, load_template_set(named_template_set(name, TEMPLATES_DIR)))
        for name in _set_names(args.template_sets)
    ]


def _backends_config(path: Path, vlm: Path | None) -> BackendsConfig:
    """The models configuration; with --vlm, its `vlm` section replaced by the file's, which
    holds that section and nothing else. Raises `ModelConfigError`."""
    config = BackendsConfig.from_file(path)
    if vlm is None:
        return config
    try:
        data = yaml.safe_load(vlm.read_bytes())
    except (OSError, yaml.YAMLError):
        raise ModelConfigError("--vlm: the file cannot be read as YAML") from None
    if not isinstance(data, dict) or set(data) != {VLM_SECTION}:
        raise ModelConfigError(f"--vlm: give a YAML file with a {VLM_SECTION!r} section only")
    return BackendsConfig.from_mapping({**config.model_dump(), VLM_SECTION: data[VLM_SECTION]})


def _region_concepts(vocabulary: Vocabulary) -> list[str]:
    """Every concept a region read lists or asks, in the vocabulary's region order; OTHER
    last."""
    concepts: dict[str, None] = {}
    for region in vocabulary.region_ids():
        question_set = vocabulary.question_set(region)
        concepts.update(dict.fromkeys(question_set.finding_concepts + question_set.yes_no_concepts))
    other = [OTHER_CONCEPT_ID] if OTHER_CONCEPT_ID in concepts else []
    return [c for c in concepts if c != OTHER_CONCEPT_ID] + other


def _looks_like_mimic(folder: Path) -> bool:
    if "mimic" in folder.name.lower():
        return True
    for path in folder.rglob("*"):
        relative = path.relative_to(folder).as_posix()
        if "mimic" in relative.lower() or _MIMIC_LAYOUT.search(relative):
            return True
    return False


class _UnflaggedQuality:
    """SMOKE-ONLY diagnostic: the standard QUALITY_CHECK runner, whose region flags are then
    cleared. The call and its reply are logged as usual; the quality fields are kept."""

    def __init__(self, runner: NodeRunner) -> None:
        self.runner = runner

    def run(self, state: State) -> tuple[State, Outcome]:
        new, outcome = self.runner.run(state)
        if new.quality.flags:
            new = new.model_copy(update={"quality": new.quality.model_copy(update={"flags": []})})
        return new, outcome


def _runners(vocabulary: Vocabulary, ignore_quality_flags: bool) -> NodeRunners:
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    runners = standard_runners(vocabulary, RunnerConfig(classifier_table=table))
    if not ignore_quality_flags:
        return runners
    quality = runners.factories[NodeType.QUALITY_CHECK]

    def unflagged(ctx: NodeContext) -> NodeRunner:
        return _UnflaggedQuality(quality(ctx))

    factories = {**runners.factories, NodeType.QUALITY_CHECK: unflagged}
    return NodeRunners(factories=factories, forced_template=runners.forced_template)


def _smoke_graph(graph: Graph) -> Graph:
    budget = graph.budget.model_copy(
        update={
            "max_calls": SMOKE_MAX_CALLS,
            "reserved_for_guaranteed": SMOKE_RESERVED_FOR_GUARANTEED,
        }
    )
    return graph.model_copy(update={"budget": budget})


def _config(backends: Any) -> dict[str, Any]:
    return {BACKEND_KIND: backends.backend_kind, SMOKE_TEST: True, **backends.manifest_config()}


def _stamp() -> str:
    return re.sub(r"[^0-9T]", "", utc_now()[:19]) + "Z"


def _run_graph(
    backends: Any,
    vocabulary: Vocabulary,
    images: ImageStore,
    out: Path,
    refs: list[str],
    name: str | None = None,
    ignore_quality_flags: bool = False,
) -> Path:
    graph = _smoke_graph(GraphRegistry(REGISTRY_DIR).get(SEED_GRAPH_ID))
    runners = _runners(vocabulary, ignore_quality_flags)
    run_id = f"smoke-D-{name}-{_stamp()}" if name else f"smoke-D-{_stamp()}"
    config = {**_config(backends), "smoke_max_calls": SMOKE_MAX_CALLS}
    if name:
        config["template_set_name"] = name
    if ignore_quality_flags:
        config[QUALITY_FLAGS_IGNORED] = True
    manifest = RunManifest.for_run(
        run_id=run_id,
        arm=Arm.D,
        split=Split.SMOKE,
        graph=graph,
        vocabulary=vocabulary,
        config=config,
    )
    run_dir = out / run_id
    with JsonlTracer(run_dir, manifest=manifest) as tracer:
        for ref in refs:
            execute(
                graph,
                StudyInput(study_id=ref, split=Split.SMOKE, arm=Arm.D, image_ref=ref),
                vocabulary=vocabulary,
                backends=backends.executor_backends(),
                tracer=tracer,
                runners=runners,
                config=ExecutorConfig(run_id=run_id),
            )
    return run_dir


def _run_single_pass(backends: Any, out: Path, refs: list[str]) -> Path:
    run_id = f"smoke-A-{_stamp()}"
    manifest = SinglePassManifest(
        run_id=run_id, arm=Arm.A, split=Split.SMOKE, config=_config(backends)
    )
    run_dir = out / run_id
    with SinglePassTracer(run_dir, manifest) as tracer:
        studies = [SinglePassStudy(study_id=ref, image_ref=ref) for ref in refs]
        run_single_pass(studies, backends.free_text, tracer)
    return run_dir


def _timings(name: str, values: Sequence[float]) -> str:
    if not values:
        return f"  {name}: none"
    return (
        f"  {name}: mean {statistics.mean(values):.2f}, median {statistics.median(values):.2f}, "
        f"max {max(values):.2f}"
    )


def _calls_per_study(counts: Sequence[int]) -> str:
    return f"  calls per study: mean {statistics.mean(counts):.1f}, max {max(counts)}"


def _four(o: ConceptOutcomes) -> str:
    return f"{o.present:>3} {o.indeterminate:>3} {o.absent:>3} {o.not_read:>3}"


def _counts(outcomes: ReadOutcomes) -> list[str]:
    """Per concept, what the region reads' replies said and what the evidence kept; the
    zooms' answers."""
    concepts = outcomes.concepts
    width = max((len(c) for c in concepts), default=0)
    lines = [
        f"  region reads, studies of {outcomes.studies}, per concept present / indeterminate / "
        "absent / none: what the replies said | what the evidence kept"
    ]
    lines += [
        f"    {c:<{width}}  {_four(o)}   | {_four(outcomes.kept[c])}" for c, o in concepts.items()
    ]
    zooms = ", ".join(f"{answer} {n}" for answer, n in outcomes.zooms.items())
    lines.append(f"  zooms: {zooms}")
    return lines


def _three(o: ConceptOutcomes) -> str:
    return f"{o.present}/{o.indeterminate}/{o.absent}"


def _compared(sets: list[tuple[str, ReadOutcomes]]) -> list[str]:
    """The sets side by side, each as what the replies said and what the evidence kept: per
    concept present/indeterminate/absent; the zooms' answers (present_definite/
    present_probable/indeterminate/absent/unparsed) and the calls per study, said only."""
    rows: list[tuple[str, list[str]]] = [
        ("set", [f"{name} {part}" for name, _ in sets for part in ("said", "kept")])
    ]
    for concept in sets[0][1].concepts:
        cells = []
        for _, outcomes in sets:
            cells += [_three(outcomes.concepts[concept]), _three(outcomes.kept[concept])]
        rows.append((concept, cells))
    rows.append(
        ("zooms", [cell for _, o in sets for cell in ("/".join(map(str, o.zooms.values())), "-")])
    )
    rows.append(
        (
            "calls per study",
            [
                cell
                for _, o in sets
                for cell in (
                    f"{o.calls_per_study:.1f}" if o.calls_per_study is not None else "n/a",
                    "-",
                )
            ],
        )
    )
    width = max(len(label) for label, _ in rows)
    cell = max(len(c) for _, cells in rows for c in cells)
    lines = [
        f"template sets compared (arm D, studies of {sets[0][1].studies}; per concept "
        "present/indeterminate/absent, as the replies said and as the evidence kept; zooms "
        "present_definite/present_probable/indeterminate/absent/unparsed):"
    ]
    lines += [
        f"  {label:<{width}}  " + "  ".join(f"{c:>{cell}}" for c in cells) for label, cells in rows
    ]
    return lines


def _file_names(images: ImageStore, folder: Path, refs: list[str]) -> dict[str, str]:
    """Each image's path in the folder, by file hash, in name order: what --show-output
    prints, since the hash order the images run in maps back to no file."""
    names = {ref: images.path(ref).relative_to(folder).as_posix() for ref in refs}
    return dict(sorted(names.items(), key=lambda item: item[1]))


def _report_graph(
    run_dir: Path,
    show: bool,
    names: dict[str, str],
    concepts: list[str],
    label: str = "",
) -> ReadOutcomes:
    run = load_run(run_dir)
    print(f"arm D (seed graph){label}: studies {len(run.studies)}")
    failures = Counter(c.node_id for c in run.calls if c.status is Outcome.PARSE_FAIL)
    listed = ", ".join(f"{node} {n}" for node, n in sorted(failures.items())) or "none"
    print(f"  parse failures per node: {listed}")
    print(_calls_per_study([s.totals.calls for s in run.studies]))
    print(
        _timings(
            "seconds per call", [c.latency_s for c in run.calls if c.status is not Outcome.ERROR]
        )
    )
    if show:
        by_hash = {s.study_hash: s for s in run.studies}
        for ref, name in names.items():
            report = by_hash[ref].final_state.report
            print(f"  {name} report: {report.text if report else ''}")
    outcomes = read_outcomes(run, concepts)
    for line in _counts(outcomes):
        print(line)
    return outcomes


def _report_single_pass(run_dir: Path, show: bool, names: dict[str, str]) -> None:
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
    if show:
        by_hash = {s.study_hash: s for s in run.studies}
        for ref, name in names.items():
            print(f"  {name} findings: {by_hash[ref].findings}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test the real models on public images.")
    parser.add_argument("--images", type=Path, required=True, help="a folder of public images")
    parser.add_argument("--config", type=Path, required=True, help="the models configuration")
    parser.add_argument(
        "--vlm",
        type=Path,
        help="a YAML file with a 'vlm' section that replaces the configuration's for this run "
        "(e.g. MedGemma-4B); its roles, text models and classifier are kept",
    )
    parser.add_argument("--out", type=Path, required=True, help="where the run logs go")
    parser.add_argument(
        "--templates",
        type=Path,
        help="a template set (default: the placeholder set; the draft set is "
        "config/templates/templates_v0.1.yaml)",
    )
    parser.add_argument(
        "--template-sets",
        help="run arm D once per named region-read variant, on the same images: "
        f"{', '.join(TEMPLATE_SET_NAMES)} (comma-separated; not with --templates)",
    )
    parser.add_argument(
        "--ignore-quality-flags",
        action="store_true",
        help="SMOKE-ONLY diagnostic: clear QUALITY_CHECK's region flags in arm D (the check "
        "still runs and is logged); recorded in the manifest",
    )
    parser.add_argument("--arms", type=_arms, default=ARMS, help="D, A or both (default)")
    parser.add_argument("--limit", type=int, help="at most this many images")
    parser.add_argument("--show-output", action="store_true", help="also print report text")
    args = parser.parse_args(argv)

    out = args.out.resolve()
    if out.is_relative_to(REPO_ROOT.resolve()) and not out.is_relative_to(
        (REPO_ROOT / "runs").resolve()
    ):
        print(
            "error: --out is inside the repository: give runs/<name> (git-ignored) or a folder "
            "outside it",
            file=sys.stderr,
        )
        return 2
    if not args.images.is_dir():
        print("error: --images is not a folder", file=sys.stderr)
        return 2
    if _looks_like_mimic(args.images):
        print(
            "error: the image folder looks like MIMIC-CXR; the smoke test takes public, "
            "non-MIMIC images only",
            file=sys.stderr,
        )
        return 2
    if args.templates is not None and args.template_sets is not None:
        print("error: give --templates or --template-sets, not both", file=sys.stderr)
        return 2
    try:
        config = _backends_config(args.config, args.vlm)
        sets = _template_sets(args)
        templates = sets[0][1]
        images = ImageStore.from_directory(args.images)
        vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
        backends = BACKEND_FACTORY(config, templates, images, vocabulary)
    except (ModelConfigError, TemplateError, BackendUnavailable) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    refs = images.refs()[: args.limit] if args.limit else images.refs()
    names = _file_names(images, args.images, refs)
    if args.show_output and hasattr(sys.stdout, "reconfigure"):
        # model text may hold characters the console cannot encode (e.g. cp1252 on Windows)
        sys.stdout.reconfigure(errors="backslashreplace")

    if any(t.status == "placeholder" for _, t in sets):
        print("PLACEHOLDER TEMPLATES: smoke test only; nothing here is a result")
    if backends.backend_kind == BackendKind.SCRIPTED.value:
        print("SIMULATED: scripted backends")
    if args.ignore_quality_flags and "D" in args.arms:
        print("QUALITY FLAGS IGNORED: diagnostic run; arm D's quality check flags no region")
    vlm = backends.manifest_config()["models"]["vlm"]
    print(f"vlm: {vlm.get('model_id')} @ {str(vlm.get('revision', 'n/a'))[:12]}")
    print(f"image processor: {(vlm.get('image_processor') or {}).get('class', 'n/a')}")
    print(f"images: {len(refs)}")
    if "D" in args.arms:
        concepts = _region_concepts(vocabulary)
        compared = []
        for name, chosen in sets:
            run_with = backends if chosen is templates else backends.with_templates(chosen)
            run_dir = _run_graph(
                run_with, vocabulary, images, out, refs, name, args.ignore_quality_flags
            )
            label = f", template set {name} ({chosen.id})" if name else ""
            outcomes = _report_graph(run_dir, args.show_output, names, concepts, label)
            compared.append((name or chosen.id, outcomes))
        if len(compared) > 1:
            for line in _compared(compared):
                print(line)
    if "A" in args.arms:
        _report_single_pass(_run_single_pass(backends, out, refs), args.show_output, names)
    peak = backends.peak_gpu_memory_bytes()
    print(f"peak GPU memory: {f'{peak / 2**30:.2f} GiB' if peak else 'not available'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
