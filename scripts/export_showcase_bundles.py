"""Export demo case bundles for the showcase webapp.

Runs the scripted demo scenarios (demo_run.py: the five seed scenarios and the showcase-only
ones) and exports each as a self-contained JSON bundle in webapp/public/demo/cases/{name}/,
plus a manifest and a vocabulary summary. The showcase pages load these statically — no
backend needed. A case card lists its report's finding sentences, as the run wrote them.

    uv run python scripts/export_showcase_bundles.py          # write the files
    uv run python scripts/export_showcase_bundles.py --check  # exit 1 if manifest is stale

The case bundles use the same API response types (GraphDetail, StudyRecord, StudySteps) so
the frontend's existing pure functions work on them unchanged.
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from chestxpg.vocab import load_vocabulary
from chestxpg.webapi.app import create_app
from chestxpg.webapi.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "webapp" / "public" / "demo"
VOCAB_PATH = ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
API = "/api/v1"
SEED_ID = "seed-v0-draft"

CASE_DESCRIPTIONS: dict[str, dict[str, Any]] = {
    "normal": {
        "name": "Normal Study",
        "description": (
            "A chest radiograph with no significant abnormalities. Demonstrates "
            "the full procedural graph traversal with all regions assessed as normal."
        ),
    },
    "effusion-left-indeterminate": {
        "name": "Left Pleural Effusion",
        "description": (
            "A study showing a possible left-sided pleural effusion. The procedural "
            "graph triggers a zoom on the left hemithorax for closer assessment."
        ),
    },
    "pneumothorax-side-unspecified": {
        "name": "Pneumothorax",
        "description": (
            "A study with a pneumothorax finding where the side is initially "
            "unspecified, triggering additional verification steps."
        ),
    },
    "consolidation-right-indeterminate": {
        "name": "Right Consolidation",
        "description": (
            "A study with possible right lower lobe consolidation. The graph "
            "triggers a zoom on the right hemithorax to gather supporting evidence."
        ),
    },
    "cardiomegaly-probable": {
        "name": "Probable Cardiomegaly",
        "description": (
            "A study showing probable cardiomegaly detected during the heart region assessment."
        ),
    },
    "multiple-findings": {
        "name": "Multiple Findings",
        "description": (
            "The Pneumothorax case's radiograph, with three findings scripted from its NIH "
            "labels: a definite left pneumothorax, a probable left pleural effusion and "
            "possible left lower-zone atelectasis. Its report shows each sentence form the "
            "code writes: definite, probable and possible, with side and zone."
        ),
    },
}

FINDING = "finding"  # a report sentence's kind


def _demo_module() -> Any:
    spec = importlib.util.spec_from_file_location("demo_run", ROOT / "scripts" / "demo_run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _get(client: Any, path: str) -> Any:
    response = client.get(API + path)
    response.raise_for_status()
    return response.json()


def _encode(data: Any) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _build_vocab_summary() -> dict[str, Any]:
    vocab = load_vocabulary(VOCAB_PATH)
    regions = []
    for rid in vocab.region_ids():
        qs = vocab.question_set(rid)
        regions.append(
            {
                "id": rid,
                "display": vocab.region_display(rid),
                "scope": vocab.region_scope(rid),
                "concepts": list(qs.finding_concepts),
            }
        )
    concepts = []
    for cid in vocab.concept_ids():
        c = vocab.concept(cid)
        concepts.append(
            {
                "id": cid,
                "display": c.display,
                "pertinent_negative": c.pertinent_negative,
                "owner_region": c.owner_region,
            }
        )
    return {"regions": regions, "concepts": concepts}


def build() -> dict[str, bytes]:
    """path (relative to DEMO_DIR) -> content."""
    import warnings

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")
        from fastapi.testclient import TestClient

    module = _demo_module()
    ticks = itertools.count()

    def clock() -> str:
        minutes, seconds = divmod(next(ticks), 60)
        return f"2026-10-20T00:{minutes:02d}:{seconds:02d}Z"

    files: dict[str, bytes] = {}

    scenarios = [*module.SCENARIOS, *module.SHOWCASE_SCENARIOS]
    with tempfile.TemporaryDirectory() as tmp:
        timer = itertools.count()
        run_dir: Path = module.run_demo(
            Path(tmp),
            clock=clock,
            timer=lambda: float(next(timer)),
            code_version="showcase",
            scenarios=scenarios,
        )
        run = run_dir.name
        settings = Settings(runs_dir=Path(tmp), code_version="showcase")
        client = TestClient(create_app(settings))

        graph = _get(client, f"/graphs/{SEED_ID}")
        manifest_cases = []

        for scenario in scenarios:
            name: str = scenario.name
            base = f"/runs/{run}/studies/{scenario.study_id}"
            study = _get(client, base)
            steps = _get(client, f"{base}/steps")

            desc = CASE_DESCRIPTIONS.get(name, {})
            sentences = study["final_state"]["report"]["sentences"]
            meta = {
                "id": name,
                "name": desc.get("name", name),
                "description": desc.get("description", ""),
                "findings": [s["text"] for s in sentences if s["kind"] == FINDING],
            }
            images = {
                "full": f"/demo/cases/{name}/full.jpg",
                "crop_left": f"/demo/cases/{name}/crop_left.jpg",
                "crop_right": f"/demo/cases/{name}/crop_right.jpg",
            }
            case_bundle = {
                "meta": meta,
                "graph": graph,
                "study": study,
                "steps": steps,
                "images": images,
            }
            files[f"cases/{name}/case.json"] = _encode(case_bundle)

            step_count = len(steps.get("steps", []))
            manifest_cases.append(
                {
                    "id": name,
                    "name": meta["name"],
                    "description": meta["description"],
                    "findings": meta["findings"],
                    "stepCount": step_count,
                    "imageUrl": images["full"],
                }
            )

    files["manifest.json"] = _encode({"cases": manifest_cases})
    files["vocabulary-summary.json"] = _encode(_build_vocab_summary())
    return files


def stale(files: dict[str, bytes]) -> list[str]:
    return [
        name
        for name, content in files.items()
        if not (DEMO_DIR / name).is_file() or (DEMO_DIR / name).read_bytes() != content
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a file is stale")
    args = parser.parse_args(argv)
    files = build()
    if args.check:
        names = stale(files)
        for name in names:
            print(f"stale: webapp/public/demo/{name}")
        return 1 if names else 0
    for name, content in files.items():
        path = DEMO_DIR / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        print(f"wrote webapp/public/demo/{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
