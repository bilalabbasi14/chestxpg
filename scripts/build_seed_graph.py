"""Build the seed graph `seed-v0-draft` (decision 0012) and register it as a draft in `graphs/`;
then build `seed-v1`, the same graph frozen at M3, and register and freeze it as the draft's child.

`seed-v1` (spec v0.8 §3.1, §14 M3; decision 0012 amendment 2026-11-24) differs from the draft
only in its identity, its integer call cap (29, spec §20 #42 decided 2026-11-23) and the frozen
vocabulary's SHA-256 (vocabulary 1.0.0, M2b). It is validated with the hash required and the
classifier table's concepts, then frozen; freezing is irreversible.

Run after changing this file, then review the diff:

    uv run python scripts/build_seed_graph.py

Review this builder, not the JSON: an integrity test checks that the registered file equals
`build()` byte for byte. Re-running with unchanged content is a no-op; a changed graph under
the same ID is refused by the registry (delete the old file and index row deliberately).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from chestxpg.executor import reserve_at_start
from chestxpg.executor.runners import load_classifier_table
from chestxpg.graph import Graph
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry, RegistryEntry
from chestxpg.validation import load_template_ids, validate_and_freeze
from chestxpg.vocab import load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
VOCAB_PATH = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
REGISTRY_DIR = REPO_ROOT / DEFAULT_REGISTRY_DIR
GRAPH_ID = "seed-v0-draft"
FROZEN_ID = "seed-v1"
# spec §20 #42, decided 2026-11-23 from P0: the integer call cap (worst case 28, reserve 14)
FROZEN_MAX_CALLS = 29
TEMPLATE_MANIFEST = REPO_ROOT / "graphs" / "templates.txt"
CLASSIFIER_TABLE = REPO_ROOT / "config" / "classifier_table.yaml"

# D1 [CLIN]: the spec coverage-list order (§3.1).
REGIONS = [
    "airway_mediastinum",
    "lung_right",
    "lung_left",
    "pleura",
    "heart",
    "bones_soft_tissue",
    "devices",
]

# D9 [CLIN]: procedural edge text (§3.1 example, §7.4).
PLEURA_PITFALLS = (
    "Do not change an entry unless the re-read is independent and agrees with another source."
)
LUNG_PITFALLS = "Do not change an entry unless an independent source agrees."
HEART_PITFALLS = "Do not change an entry unless the classifier agrees with another source."

# D5: triggered from assess_pleura; `n/a` (unspecified side) fires both sides.
TRIGGERED = [
    # (node id, concept, side, guidance)
    (
        "zoom_effusion_left",
        "PLEURAL_EFFUSION",
        "left",
        "Re-examine the left costophrenic region on the left-hemithorax crop before recording.",
    ),
    (
        "zoom_effusion_right",
        "PLEURAL_EFFUSION",
        "right",
        "Re-examine the right costophrenic region on the right-hemithorax crop before recording.",
    ),
    (
        "zoom_pneumothorax_left",
        "PNEUMOTHORAX",
        "left",
        "Re-examine the left pleural space for pneumothorax using the left-hemithorax crop.",
    ),
    (
        "zoom_pneumothorax_right",
        "PNEUMOTHORAX",
        "right",
        "Re-examine the right pleural space for pneumothorax using the right-hemithorax crop.",
    ),
]

# D6: advised ZOOMs at the lung DECIDEs: (node id, concept, wording of the target).
LUNG_OPTIONS = [
    ("zoom_consolidation", "CONSOLIDATION", "consolidation"),
    ("zoom_lesion", "LUNG_LESION", "pulmonary nodule or mass"),
]


def _vocabulary_version() -> str:
    data: dict[str, Any] = yaml.safe_load(VOCAB_PATH.read_text(encoding="utf-8"))
    return str(data["metadata"]["version"])


def _assess(region: str) -> dict[str, Any]:
    return {
        "id": f"assess_{region}",
        "type": "ASSESS_REGION",
        "covers": [region],
        "operation": "vlm_query",
        "input": "full_image",  # D4
        "prompt_template": f"assess_region:{region}",
        "output_schema": f"region_findings_v2:{region}",
        "max_calls": 2,  # 1 + one parse retry (§3.1)
    }


def _next(source: str, target: str) -> dict[str, Any]:
    return {"source": source, "target": target, "relation": "NEXT"}


def build() -> Graph:
    nodes: list[dict[str, Any]] = [
        {"id": "start", "type": "START"},
        {"id": "quality_check", "type": "QUALITY_CHECK"},
    ]
    edges: list[dict[str, Any]] = [_next("start", "quality_check")]

    # D2, D3: 7 x (ASSESS_REGION -> DECIDE), then one RECORD.
    previous = "quality_check"
    for region in REGIONS:
        nodes += [_assess(region), {"id": f"decide_{region}", "type": "DECIDE"}]
        edges += [
            _next(previous, f"assess_{region}"),
            _next(f"assess_{region}", f"decide_{region}"),
        ]
        previous = f"decide_{region}"
    proceed = {
        region: f"assess_{REGIONS[i + 1]}" if i + 1 < len(REGIONS) else "record"
        for i, region in enumerate(REGIONS)
    }

    # D2, D8: RECORD -> VERIFY (V1) -> GENERATE_REPORT -> FINAL_CHECK (F1) -> END.
    nodes += [
        {"id": "record", "type": "RECORD"},
        {"id": "verify", "type": "VERIFY_EVIDENCE", "variant": "V1_independent_support"},
        {"id": "generate_report", "type": "GENERATE_REPORT"},
        {"id": "final_check", "type": "FINAL_CHECK", "variant": "F1_full"},
        {"id": "end", "type": "END"},
    ]
    edges += [
        _next(previous, "record"),
        _next("record", "verify"),
        _next("verify", "generate_report"),
        _next("generate_report", "final_check"),
        _next("final_check", "end"),
    ]

    # D5: triggered zooms from the pleura read; each returns to decide_pleura.
    for node_id, concept, side, guidance in TRIGGERED:
        nodes.append({"id": node_id, "type": "ZOOM", "crop": f"crop:{side}", "concept": concept})
        sides = "[" + ",".join(f"'{s}'" for s in (side, "bilateral", "n/a")) + "]"
        edges += [
            {
                "source": "assess_pleura",
                "target": node_id,
                "relation": "TRIGGERS",
                "condition": f"any(e.concept=='{concept}' and e.side in {sides}"
                " and e.assertion=='indeterminate')",
                "guidance": guidance,
                "pitfalls": PLEURA_PITFALLS,
            },
            _next(node_id, "decide_pleura"),
        ]

    # D6: advised zooms at each lung DECIDE; each returns to the DECIDE's proceed target.
    for region, side in (("lung_right", "right"), ("lung_left", "left")):
        for prefix, concept, wording in LUNG_OPTIONS:
            node_id = f"{prefix}_{side}"
            nodes.append(
                {"id": node_id, "type": "ZOOM", "crop": f"crop:{side}", "concept": concept}
            )
            edges += [
                {
                    "source": f"decide_{region}",
                    "target": node_id,
                    "relation": "OPTION",
                    "condition": f"any(e.concept=='{concept}' and e.region=='{region}'"
                    " and e.assertion=='indeterminate')",
                    "guidance": f"Re-examine the {side} lung for {wording}"
                    f" using the {side}-hemithorax crop.",
                    "pitfalls": LUNG_PITFALLS,
                },
                _next(node_id, proceed[region]),
            ]

    # D6: advised classifier second read at the heart DECIDE.
    # decision 0012 D6: re-examine the heart for cardiomegaly (decision 0019)
    nodes.append({"id": "second_read_heart", "type": "SECOND_READ", "concepts": ["CARDIOMEGALY"]})
    edges += [
        {
            "source": "decide_heart",
            "target": "second_read_heart",
            "relation": "OPTION",
            "condition": "any(e.concept=='CARDIOMEGALY'"
            " and e.assertion in ['present_probable','indeterminate'])",
            "guidance": "Re-examine the heart for cardiomegaly using the classifier second read.",
            "pitfalls": HEART_PITFALLS,
        },
        _next("second_read_heart", proceed["heart"]),
    ]

    data: dict[str, Any] = {
        "graph_id": GRAPH_ID,  # D13
        "parent_id": None,
        "schema_version": "1.1",
        "vocabulary_version": _vocabulary_version(),
        "vocabulary_sha256": None,  # D13: recorded at freeze, after M2b
        "cycle_policy": {"allow_cycles": True, "max_revisits_per_node": 1},  # §3.1
        "coverage_list": REGIONS,
        # D13 / §3.1: the cap is set from P0; the reserve at START is written below.
        "budget": {"max_calls": "<set from P0>", "reserved_for_guaranteed": 0},
        "nodes": nodes,
        "edges": edges,
    }
    # V7-13: the builder writes the executor's reserve at START (14), a reviewable number
    # that B5 checks against the graph.
    reserve = reserve_at_start(Graph.model_validate(data), load_vocabulary(VOCAB_PATH))
    assert reserve is not None, "the seed must be runnable"
    data["budget"]["reserved_for_guaranteed"] = reserve
    return Graph.model_validate(data)


def build_frozen() -> Graph:
    """`seed-v1`: the draft with its final identity, the integer cap and the vocabulary hash."""
    draft = build()
    vocabulary = load_vocabulary(VOCAB_PATH)
    return draft.model_copy(
        update={
            "graph_id": FROZEN_ID,
            "parent_id": GRAPH_ID,
            "vocabulary_sha256": vocabulary.sha256,
            "budget": draft.budget.model_copy(update={"max_calls": FROZEN_MAX_CALLS}),
        }
    )


def register(root: Path = REGISTRY_DIR) -> RegistryEntry:
    return GraphRegistry(root).register(build())


def register_frozen(root: Path = REGISTRY_DIR) -> RegistryEntry:
    """Register `seed-v1` (after the draft, its parent) and freeze it once it validates."""
    registry = GraphRegistry(root)
    registry.register(build())
    registry.register(build_frozen())
    vocabulary = load_vocabulary(VOCAB_PATH)
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    return validate_and_freeze(
        registry,
        FROZEN_ID,
        vocabulary,
        load_template_ids(TEMPLATE_MANIFEST),
        classifier_concepts={row.concept for row in table.values()},
    )


if __name__ == "__main__":
    entry = register()
    print(f"registered {entry.graph_id} ({entry.status.value}) sha256 {entry.sha256}")
    frozen = register_frozen()
    print(f"registered {frozen.graph_id} ({frozen.status.value}) sha256 {frozen.sha256}")
