"""Export the reviewer web app's test fixtures (decision 0013).

The frontend cannot run the Python validator, diff or renderer, so its tests read what the
API serves, exported here into webapp/src/test-fixtures/:

- graphs.json: GET /graphs/{id} for the registered seed, every valid fixture graph and the
  invalid fixtures used by the validation tests, with the lists of valid and invalid IDs;
- validation.json: GET /graphs/{id}/validation for the seed (B5 placeholder cap), the
  backbone, and invalid fixtures failing at an edge, a node and the graph (B6, B7, B5);
- diffs.json: GET /graphs/diff for the viz diff test pairs;
- viz_styles.json: the viz colour tables (node kinds, diff statuses, diff links), which the
  app's styles must match;
- runs.json: GET /meta, /runs/{run} and /runs/{run}/studies for a SIMULATED demo run written
  by scripts/demo_run.py into a temporary runs directory (fixed clock and code version);
- studies.json: GET /runs/{run}/studies/{hash} and .../steps for each of the demo run's
  scenarios, keyed by scenario name (compact JSON: the steps carry the state after each
  step).

    uv run python scripts/export_webapp_fixtures.py          # write the files
    uv run python scripts/export_webapp_fixtures.py --check  # exit 1 if any is stale

A Python integrity test runs the check, so the fixtures cannot drift from the API.
"""

import argparse
import importlib.util
import itertools
import json
import sys
import tempfile
import warnings
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from chestxpg.graph import Graph
from chestxpg.graph.io import load_graph
from chestxpg.graph.registry import GraphRegistry
from chestxpg.viz.diff import LINK_STYLES, STATUS_STYLES
from chestxpg.viz.render import CLASS_STYLES
from chestxpg.webapi.app import create_app
from chestxpg.webapi.settings import Settings

# Starlette's test client warns about httpx (the pytest config ignores the same warning).
with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")
    from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "webapp" / "src" / "test-fixtures"
FIXTURES = ROOT / "tests" / "fixtures"
VALID = FIXTURES / "graphs" / "valid"
INVALID = FIXTURES / "graphs" / "invalid"
SEED_ID = "seed-v0-draft"
API = "/api/v1"

# Failures at an edge, at a node and at graph level (a B5 that is not the placeholder cap).
INVALID_FIXTURES = ("B6_condition_syntax", "B7_template_missing", "B5_cap_too_low")
# The viz diff test pairs (tests/unit/viz/test_diff.py), all from the backbone.
DIFF_TARGETS = ("verifier_v2", "merged_lungs", "reordered_regions", "decide_zoom_record_loop")
GUIDANCE_CHANGED = "backbone-guidance-changed"


def _encode(data: Any) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _guidance_changed(backbone: Graph) -> Graph:
    """The viz test's edge-text change: edge 4's guidance rewritten."""
    data: dict[str, Any] = json.loads(backbone.model_dump_json())
    data["graph_id"] = GUIDANCE_CHANGED
    data["edges"][3]["guidance"] = "Re-examine the right lung on the crop."
    return Graph.model_validate(data)


def _demo_module() -> Any:
    spec = importlib.util.spec_from_file_location("demo_run", ROOT / "scripts" / "demo_run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


def _demo() -> tuple[dict[str, Any], dict[str, Any]]:
    """What the API serves for the demo run, written into a temporary runs directory with a
    fixed clock: (meta, run detail and study list; each scenario's study and steps)."""
    module = _demo_module()
    ticks = itertools.count()

    def clock() -> str:  # one second per call, as valid UTC timestamps
        minutes, seconds = divmod(next(ticks), 60)
        return f"2026-10-20T00:{minutes:02d}:{seconds:02d}Z"

    with tempfile.TemporaryDirectory() as tmp:
        timer = itertools.count()
        run_dir: Path = module.run_demo(
            Path(tmp),
            clock=clock,
            timer=lambda: float(next(timer)),  # one second per reading of the executor clock
            code_version="fixtures",
        )
        run = run_dir.name
        client = TestClient(create_app(Settings(runs_dir=Path(tmp), code_version="fixtures")))
        runs = {
            "run": run,
            "meta": _get(client, "/meta"),
            "detail": _get(client, f"/runs/{run}"),
            "studies": _get(client, f"/runs/{run}/studies"),
        }
        scenarios = {}
        for scenario in module.SCENARIOS:
            base = f"/runs/{run}/studies/{scenario.study_id}"
            scenarios[scenario.name] = {
                "study_hash": scenario.study_id,
                "study": _get(client, base),
                "steps": _get(client, f"{base}/steps"),
            }
        return runs, {"run": run, "scenarios": scenarios}


def _compact(data: Any) -> bytes:
    text = json.dumps(data, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    return (text + "\n").encode()


def _register_all(registry: GraphRegistry, graphs: Sequence[Graph]) -> None:
    """Register parents before children (the registry refuses an unregistered parent)."""
    pending = list(graphs)
    while pending:
        ready = [g for g in pending if g.parent_id is None or g.parent_id in set(registry.ids())]
        if not ready:
            raise SystemExit(f"unregistrable parents: {[g.graph_id for g in pending]}")
        for graph in ready:
            registry.register(graph)
            pending.remove(graph)


@contextmanager
def _clients() -> Iterator[tuple[TestClient, TestClient, list[str], dict[str, str]]]:
    """A client on the real registry and one on a temporary registry of fixture graphs."""
    valid = {p.stem: load_graph(p) for p in sorted(VALID.glob("*.json"))}
    invalid = {name: load_graph(INVALID / f"{name}.json") for name in INVALID_FIXTURES}
    extra = _guidance_changed(valid["backbone"])
    with tempfile.TemporaryDirectory() as tmp:
        _register_all(GraphRegistry(Path(tmp)), [*valid.values(), *invalid.values(), extra])
        fixture_settings = Settings(
            graphs_dir=Path(tmp),
            vocabulary_path=FIXTURES / "vocab" / "validator.yaml",
            template_manifest_path=FIXTURES / "graphs" / "templates.txt",
            classifier_table_path=FIXTURES / "graphs" / "classifier_table.yaml",
            code_version="fixtures",
        )
        seed = TestClient(create_app(Settings(code_version="fixtures")))
        fixtures = TestClient(create_app(fixture_settings))
        valid_ids = [g.graph_id for g in valid.values()]
        ids = {name: g.graph_id for name, g in {**valid, **invalid}.items()}
        yield seed, fixtures, valid_ids, ids


def _get(client: TestClient, path: str) -> Any:
    response = client.get(API + path)
    response.raise_for_status()
    return response.json()


def build() -> dict[str, bytes]:
    """File name -> content of every fixture file."""
    with _clients() as (seed, fixtures, valid_ids, ids):
        graphs = {SEED_ID: _get(seed, f"/graphs/{SEED_ID}")}
        for graph_id in [*valid_ids, *(ids[n] for n in INVALID_FIXTURES)]:
            graphs[graph_id] = _get(fixtures, f"/graphs/{graph_id}")
        validation = {SEED_ID: _get(seed, f"/graphs/{SEED_ID}/validation")}
        for graph_id in [ids["backbone"], *(ids[n] for n in INVALID_FIXTURES)]:
            validation[graph_id] = _get(fixtures, f"/graphs/{graph_id}/validation")
        backbone = ids["backbone"]
        targets = [ids[n] for n in DIFF_TARGETS] + [GUIDANCE_CHANGED]
        graphs[GUIDANCE_CHANGED] = _get(fixtures, f"/graphs/{GUIDANCE_CHANGED}")
        diffs = [
            {
                "old": backbone,
                "new": target,
                "diff": _get(fixtures, f"/graphs/diff?old={backbone}&new={target}"),
            }
            for target in targets
        ]
    runs, studies = _demo()
    styles = {"node_kinds": CLASS_STYLES, "diff_statuses": STATUS_STYLES, "diff_links": LINK_STYLES}
    index = {
        "seed": SEED_ID,
        "valid": sorted([SEED_ID, *valid_ids, GUIDANCE_CHANGED]),
        "invalid": sorted(ids[n] for n in INVALID_FIXTURES),
        "graphs": graphs,
    }
    return {
        "graphs.json": _encode(index),
        "validation.json": _encode(validation),
        "diffs.json": _encode(diffs),
        "viz_styles.json": _encode(styles),
        "runs.json": _encode(runs),
        "studies.json": _compact(studies),
    }


def stale(files: dict[str, bytes]) -> list[str]:
    """Names of the fixture files that are missing or differ from `files`."""
    return [
        name
        for name, content in files.items()
        if not (OUT_DIR / name).is_file() or (OUT_DIR / name).read_bytes() != content
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a file is stale")
    args = parser.parse_args(argv)
    files = build()
    if args.check:
        names = stale(files)
        for name in names:
            print(f"stale: webapp/src/test-fixtures/{name}")
        return 1 if names else 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (OUT_DIR / name).write_bytes(content)
        print(f"wrote webapp/src/test-fixtures/{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
