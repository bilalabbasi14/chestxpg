"""SIMULATED run logs for tests: the demo run's seed graph and scripted backends (decision 0011,
0012) on any study hashes, so that an export and a scoring run can follow a manifest."""

import importlib.util
import itertools
import sys
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

from chestxpg.backends.scripted import (
    ScriptedClassifier,
    ScriptedController,
    ScriptedGuidance,
    ScriptedTextLLM,
    ScriptedVLM,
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


@cache
def demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_run", REPO_ROOT / "scripts" / "demo_run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


def scripted_run(
    out_root: Path,
    study_hashes: Sequence[str],
    *,
    run_id: str = "scripted-run",
    split: Split = Split.TEST,
    config: dict[str, Any] | None = None,
    reads: Mapping[str, Mapping[str, Any]] | None = None,
) -> Path:
    """Run the demo's normal scenario on each study hash; returns the run directory. `config`
    is added to the manifest's (backend kind scripted). `reads` replaces a study's region
    replies: study hash -> {region: reply}."""
    script = demo()
    vocabulary = load_vocabulary(SPEC_VOCAB_PATH)
    graph = script.demo_graph(GraphRegistry(REPO_ROOT / DEFAULT_REGISTRY_DIR).get(script.GRAPH_ID))
    table = load_classifier_table(REPO_ROOT / DEFAULT_CLASSIFIER_TABLE, vocabulary)
    runners = standard_runners(vocabulary, RunnerConfig(classifier_table=table))
    manifest = RunManifest.for_run(
        run_id=run_id,
        arm=Arm.D,
        split=split,
        graph=graph,
        vocabulary=vocabulary,
        config={BACKEND_KIND: BackendKind.SCRIPTED.value, **(config or {})},
        code_version="test",
    )
    ticks = itertools.count()
    clock = itertools.count()
    run_dir = out_root / run_id
    with JsonlTracer(
        run_dir, manifest=manifest, clock=lambda: f"2026-11-07T00:00:{next(clock) % 60:02d}Z"
    ) as tracer:
        for study_hash in study_hashes:
            scripts: dict[str, list[Any]] = {"quality_v1": [script.QUALITY]}
            replaced = (reads or {}).get(study_hash, {})
            for region, read in {**script._normal_reads(vocabulary), **replaced}.items():
                scripts[f"assess_region:{region}"] = [read]
            backends = make_backends(
                ScriptedGuidance(["Suggested action: none"]),
                ScriptedController(["proceed"]),
                vlm=ScriptedVLM(scripts),
                text_llm=ScriptedTextLLM(),
                classifier=ScriptedClassifier({}),
            )
            execute(
                graph,
                StudyInput(study_id=study_hash, split=split, arm=Arm.D, image_ref="none"),
                vocabulary=vocabulary,
                backends=backends,
                tracer=tracer,
                runners=runners,
                config=ExecutorConfig(run_id=run_id, clock=lambda: float(next(ticks))),
            )
    return run_dir
