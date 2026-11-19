"""Smoke-test the real models on public images (spec v0.7 §9.1, §12.1, §14 M2; decision 0016).

    UV_PROJECT_ENVIRONMENT=.venv-models uv sync --extra models
    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/smoke_test_models.py \\
        --images <folder of public, non-MIMIC .png/.jpg> --config <models.yaml> \\
        --out runs/smoke [--arms D,A] [--templates <set>] [--limit N] [--show-output]

Runs the seed graph (arm D) and arm A on every image of the folder, with the models of the
configuration (see config/models.example.yaml) and, by default, the placeholder template set,
which is for smoke tests only; --templates config/templates/templates_v0.1.yaml runs the draft
set instead (decision 0017). Then prints the VLM's image processor class, per arm the parse
failures per node, the calls per study and the seconds per call, and the peak GPU memory. It
prints counts and timings only: report text only with --show-output.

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

from chestxpg.arms import (
    SinglePassManifest,
    SinglePassStudy,
    SinglePassTracer,
    load_single_pass_run,
    run_single_pass,
)
from chestxpg.enums import Arm, Outcome, Split
from chestxpg.executor import ExecutorConfig, StudyInput, execute
from chestxpg.executor.runners import (
    DEFAULT_CLASSIFIER_TABLE,
    RunnerConfig,
    load_classifier_table,
    standard_runners,
)
from chestxpg.graph import Graph
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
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
    SMOKE_TEST,
    BackendKind,
    JsonlTracer,
    RunManifest,
    load_run,
    utc_now,
)
from chestxpg.vocab import Vocabulary, load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATES = REPO_ROOT / "config" / "templates" / "smoke_placeholder.yaml"
DRAFT_TEMPLATES = REPO_ROOT / "config" / "templates" / "templates_v0.1.yaml"
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v0.2.yaml"
REGISTRY_DIR = REPO_ROOT / DEFAULT_REGISTRY_DIR
CLASSIFIER_TABLE = REPO_ROOT / DEFAULT_CLASSIFIER_TABLE
SEED_GRAPH_ID = "seed-v0-draft"
# SMOKE-ONLY: the seed's worst case (decision 0012) and its reserve at START, on an in-memory
# copy; the call cap itself is set from P0 (spec §3.1).
SMOKE_MAX_CALLS = 29  # 33 before spec v0.7.3 W-1, 30 before FINAL_CHECK lost its model call
SMOKE_RESERVED_FOR_GUARANTEED = 15
ARMS = ("D", "A")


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


def _looks_like_mimic(folder: Path) -> bool:
    if "mimic" in folder.name.lower():
        return True
    for path in folder.rglob("*"):
        relative = path.relative_to(folder).as_posix()
        if "mimic" in relative.lower() or _MIMIC_LAYOUT.search(relative):
            return True
    return False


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
    backends: Any, vocabulary: Vocabulary, images: ImageStore, out: Path, refs: list[str]
) -> Path:
    graph = _smoke_graph(GraphRegistry(REGISTRY_DIR).get(SEED_GRAPH_ID))
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    runners = standard_runners(vocabulary, RunnerConfig(classifier_table=table))
    run_id = f"smoke-D-{_stamp()}"
    config = {**_config(backends), "smoke_max_calls": SMOKE_MAX_CALLS}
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


def _report_graph(run_dir: Path, show: bool, order: list[str]) -> None:
    run = load_run(run_dir)
    print(f"arm D (seed graph): studies {len(run.studies)}")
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
        for n, ref in enumerate(order, start=1):
            report = by_hash[ref].final_state.report
            print(f"  image {n} report: {report.text if report else ''}")


def _report_single_pass(run_dir: Path, show: bool, order: list[str]) -> None:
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
        for n, ref in enumerate(order, start=1):
            print(f"  image {n} findings: {by_hash[ref].findings}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test the real models on public images.")
    parser.add_argument("--images", type=Path, required=True, help="a folder of public images")
    parser.add_argument("--config", type=Path, required=True, help="the models configuration")
    parser.add_argument("--out", type=Path, required=True, help="where the run logs go")
    parser.add_argument(
        "--templates",
        type=Path,
        default=DEFAULT_TEMPLATES,
        help="a template set (default: the placeholder set; the draft set is "
        "config/templates/templates_v0.1.yaml)",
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
    try:
        config = BackendsConfig.from_file(args.config)
        templates = load_template_set(args.templates, allow_placeholder=True)
        images = ImageStore.from_directory(args.images)
        vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
        backends = BACKEND_FACTORY(config, templates, images, vocabulary)
    except (ModelConfigError, TemplateError, BackendUnavailable) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    refs = images.refs()[: args.limit] if args.limit else images.refs()
    if args.show_output and hasattr(sys.stdout, "reconfigure"):
        # model text may hold characters the console cannot encode (e.g. cp1252 on Windows)
        sys.stdout.reconfigure(errors="backslashreplace")

    if templates.status == "placeholder":
        print("PLACEHOLDER TEMPLATES: smoke test only; nothing here is a result")
    if backends.backend_kind == BackendKind.SCRIPTED.value:
        print("SIMULATED: scripted backends")
    vlm = backends.manifest_config()["models"]["vlm"]
    print(f"vlm: {vlm.get('model_id')} @ {str(vlm.get('revision', 'n/a'))[:12]}")
    print(f"image processor: {(vlm.get('image_processor') or {}).get('class', 'n/a')}")
    print(f"images: {len(refs)}")
    if "D" in args.arms:
        _report_graph(_run_graph(backends, vocabulary, images, out, refs), args.show_output, refs)
    if "A" in args.arms:
        _report_single_pass(_run_single_pass(backends, out, refs), args.show_output, refs)
    peak = backends.peak_gpu_memory_bytes()
    print(f"peak GPU memory: {f'{peak / 2**30:.2f} GiB' if peak else 'not available'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
