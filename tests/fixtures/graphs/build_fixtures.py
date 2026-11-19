"""Builds the graph validator's fixtures (decision 0009; spec §3.4, §4.4, §14 M3).

Every fixture is the BACKBONE plus at most one named change:
- `valid/<name>.json`: the backbone and each §4.4 "allowed change"; all validate clean;
- `invalid/<CHECK>_<case>.json`: the backbone with ONE change that breaks exactly CHECK.

The output is committed; an integrity test rebuilds it into a temp directory and requires
byte-identical files (drift check). After editing this file or `../vocab/validator.yaml`,
regenerate from the repo root:

    uv run python tests/fixtures/graphs/build_fixtures.py

`valid/spec_3_1_example.json` (the verbatim §3.1 example) is not built here.
"""

import copy
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from chestxpg.executor import reserve_at_start
from chestxpg.graph import Graph as GraphModel
from chestxpg.vocab import Vocabulary, load_vocabulary

HERE = Path(__file__).resolve().parent
VOCAB_FILE = HERE.parent / "vocab" / "validator.yaml"

Graph = dict[str, Any]
Change = Callable[[Graph], None]
# `budget.reserved_for_guaranteed` left for `build` to write: the executor's reserve at START
# (V7-13). A change that sets the field itself keeps its value.
COMPUTED = None


# ---------------------------------------------------------------------------------------
# the backbone (§4.4): QUALITY_CHECK -> (ASSESS -> DECIDE) x 4 -> VERIFY(V1) ->
# GENERATE_REPORT -> FINAL_CHECK(F1), with a triggered ZOOM after the right lung and an
# advised PROBE loop at the pleura decision. Worst-case calls = 18 (validator tests).
# ---------------------------------------------------------------------------------------


def assess(node_id: str, covers: list[str], template: str, input_: str = "full_image") -> Graph:
    return {
        "id": node_id,
        "type": "ASSESS_REGION",
        "covers": covers,
        "operation": "vlm_query",
        "input": input_,
        "prompt_template": template,
        "output_schema": "region_findings_v2:" + "+".join(covers),
        "max_calls": 2,
    }


def node(node_id: str, type_: str, **fields: Any) -> Graph:
    return {"id": node_id, "type": type_, **fields}


def edge(source: str, target: str, relation: str = "NEXT", **fields: Any) -> Graph:
    return {"source": source, "target": target, "relation": relation, **fields}


ZOOM_CONDITION = "any(e.concept=='AIR_LEAK' and e.side=='right' and e.assertion=='indeterminate')"
ZOOM_GUIDANCE = "Re-examine the right lung for air leak on the right crop before recording."
ZOOM_PITFALLS = "Do not change an entry unless an independent read agrees."
PROBE_CONDITION = "any(e.concept=='PLEURAL_FLUID' and e.assertion=='indeterminate')"


def backbone() -> Graph:
    nodes = [
        node("start", "START"),
        node("quality", "QUALITY_CHECK"),
        assess("assess_lung_right", ["lung_right"], "assess_region:lung_right"),
        node("zoom_lung_right", "ZOOM", crop="crop:right", concept="AIR_LEAK"),
        node("decide_lung_right", "DECIDE"),
        assess("assess_lung_left", ["lung_left"], "assess_region:lung_left"),
        node("decide_lung_left", "DECIDE"),
        assess("assess_pleura", ["pleura"], "assess_region:pleura"),
        node("decide_pleura", "DECIDE"),
        node("probe_pleura", "PROBE", concept="PLEURAL_FLUID", k=3),
        assess("assess_heart", ["heart"], "assess_region:heart"),
        node("decide_heart", "DECIDE"),
        node("verify", "VERIFY_EVIDENCE", variant="V1_independent_support"),
        node("generate", "GENERATE_REPORT"),
        node("final", "FINAL_CHECK", variant="F1_full"),
        node("end", "END"),
    ]
    edges = [
        edge("start", "quality"),
        edge("quality", "assess_lung_right"),
        edge("assess_lung_right", "decide_lung_right"),
        edge(
            "assess_lung_right",
            "zoom_lung_right",
            "TRIGGERS",
            condition=ZOOM_CONDITION,
            guidance=ZOOM_GUIDANCE,
            pitfalls=ZOOM_PITFALLS,
        ),
        edge("zoom_lung_right", "decide_lung_right"),
        edge("decide_lung_right", "assess_lung_left"),
        edge("assess_lung_left", "decide_lung_left"),
        edge("decide_lung_left", "assess_pleura"),
        edge("assess_pleura", "decide_pleura"),
        edge(
            "decide_pleura",
            "probe_pleura",
            "OPTION",
            condition=PROBE_CONDITION,
            guidance="If pleural fluid is uncertain, prefer a repeated read.",
        ),
        edge("probe_pleura", "decide_pleura"),
        edge("decide_pleura", "assess_heart"),
        edge("assess_heart", "decide_heart"),
        edge("decide_heart", "verify"),
        edge("verify", "generate"),
        edge("generate", "final"),
        edge("final", "end"),
    ]
    return {
        "graph_id": "backbone",
        "parent_id": None,
        "schema_version": "1.1",
        "vocabulary_version": "fixture-validator-vocab 0.0.1-fixture",
        "vocabulary_sha256": hashlib.sha256(VOCAB_FILE.read_bytes()).hexdigest(),
        "cycle_policy": {"allow_cycles": True, "max_revisits_per_node": 1},
        "coverage_list": ["lung_right", "lung_left", "pleura", "heart"],
        "budget": {"max_calls": 40, "reserved_for_guaranteed": COMPUTED},
        "nodes": nodes,
        "edges": edges,
    }


# -- editing helpers ---------------------------------------------------------------------


def find(g: Graph, node_id: str) -> Graph:
    (found,) = [n for n in g["nodes"] if n["id"] == node_id]
    return found


def edge_of(g: Graph, source: str, target: str) -> Graph:
    (found,) = [e for e in g["edges"] if e["source"] == source and e["target"] == target]
    return found


def drop_nodes(g: Graph, *ids: str) -> None:
    """Remove nodes and every edge touching them."""
    g["nodes"] = [n for n in g["nodes"] if n["id"] not in ids]
    g["edges"] = [e for e in g["edges"] if e["source"] not in ids and e["target"] not in ids]


def retarget(g: Graph, source: str, old: str, new: str) -> None:
    edge_of(g, source, old)["target"] = new


def add_second_read(g: Graph, concepts: list[str], after: str = "decide_heart") -> None:
    """An advised SECOND_READ at the DECIDE `after`, returning to its NEXT target."""
    (back,) = [e["target"] for e in g["edges"] if e["source"] == after and e["relation"] == "NEXT"]
    g["nodes"].append(node("second_read", "SECOND_READ", concepts=concepts))
    g["edges"] += [
        edge(
            after,
            "second_read",
            "OPTION",
            condition="any(e.assertion=='indeterminate')",
            guidance="Ask the classifier for a second read.",
        ),
        edge("second_read", back),
    ]


def set_guidance(g: Graph, text: str) -> None:
    """Replace the edge text on the backbone's one TRIGGERS edge (assess -> zoom)."""
    edge_of(g, "assess_lung_right", "zoom_lung_right")["guidance"] = text


# ---------------------------------------------------------------------------------------
# valid: the backbone and the §4.4 allowed changes
# ---------------------------------------------------------------------------------------


def merged_lungs(g: Graph) -> None:
    """§4.4: both lungs read by one node, covers [lung_right, lung_left]."""
    drop_nodes(g, "assess_lung_left", "decide_lung_left")
    find(g, "assess_lung_right").update(
        assess(
            "assess_lung_right", ["lung_right", "lung_left"], "assess_region:lung_right+lung_left"
        )
    )
    g["edges"].insert(
        g["edges"].index(edge_of(g, "zoom_lung_right", "decide_lung_right")) + 1,
        edge("decide_lung_right", "assess_pleura"),
    )


def split_pleura(g: Graph) -> None:
    """§4.4: pleura split into right and left nodes on patient-side crops."""
    find(g, "assess_pleura").update(
        assess("assess_pleura", ["pleura"], "assess_region:pleura:crop_right", "crop:right")
    )
    after_probe = g["nodes"].index(find(g, "probe_pleura")) + 1
    g["nodes"][after_probe:after_probe] = [
        assess("assess_pleura_left", ["pleura"], "assess_region:pleura:crop_left", "crop:left"),
        node("decide_pleura_left", "DECIDE"),
    ]
    retarget(g, "decide_pleura", "assess_heart", "assess_pleura_left")
    g["edges"] += [
        edge("assess_pleura_left", "decide_pleura_left"),
        edge("decide_pleura_left", "assess_heart"),
    ]


def reordered_regions(g: Graph) -> None:
    """§4.4: regions reordered, heart first."""
    retarget(g, "quality", "assess_lung_right", "assess_heart")
    retarget(g, "decide_heart", "verify", "assess_lung_right")
    retarget(g, "decide_pleura", "assess_heart", "verify")


def no_quality_check(g: Graph) -> None:
    """§4.4: QUALITY_CHECK removed (no invariant protects it)."""
    drop_nodes(g, "quality")
    g["edges"].insert(0, edge("start", "assess_lung_right"))


def verifier_v2(g: Graph) -> None:
    """§4.4: verifier switched from V1 to V2."""
    find(g, "verify")["variant"] = "V2_keep_full_read"


def decide_zoom_record_loop(g: Graph) -> None:
    """B4 allows a cycle through DECIDE and RECORD together when it holds an optional node:
    decide_pleura -> ZOOM -> RECORD -> decide_pleura."""
    g["nodes"] += [
        node("zoom_pleura_left", "ZOOM", crop="crop:left", concept="PLEURAL_FLUID"),
        node("record_pleura_left", "RECORD"),
    ]
    g["edges"] += [
        edge(
            "decide_pleura",
            "zoom_pleura_left",
            "OPTION",
            condition="any(e.concept=='PLEURAL_FLUID' and e.side=='left')",
        ),
        edge("zoom_pleura_left", "record_pleura_left"),
        edge("record_pleura_left", "decide_pleura"),
    ]


def second_read_heart(g: Graph) -> None:
    """An advised SECOND_READ at the heart DECIDE, reading the concept the heart asks
    (decision 0019)."""
    add_second_read(g, ["BIG_HEART"])


VALID: dict[str, Change | None] = {
    "backbone": None,
    "second_read_heart": second_read_heart,
    "merged_lungs": merged_lungs,
    "split_pleura": split_pleura,
    "reordered_regions": reordered_regions,
    "no_quality_check": no_quality_check,
    "verifier_v2": verifier_v2,
    "decide_zoom_record_loop": decide_zoom_record_loop,
}


# ---------------------------------------------------------------------------------------
# invalid: backbone + ONE change, breaking exactly the named check
# († = a row of the §4.4 "rejected change" table)
# ---------------------------------------------------------------------------------------


def i1_region_deleted(g: Graph) -> None:
    """† Delete the heart node with nothing else covering the heart."""
    drop_nodes(g, "assess_heart", "decide_heart")
    g["edges"].append(edge("decide_pleura", "verify"))


def i1_conditional_assess(g: Graph) -> None:
    """† Assess pleura only if lungs are abnormal: conditional edge into ASSESS_REGION,
    plus a path that skips it."""
    edge_of(g, "decide_lung_left", "assess_pleura")["condition"] = "any(e.concept=='LUNG_SPOT')"
    g["nodes"].append(node("zoom_skip", "ZOOM", crop="crop:left", concept="LUNG_SPOT"))
    g["edges"] += [
        edge("decide_lung_left", "zoom_skip", "OPTION"),
        edge("zoom_skip", "assess_heart"),
    ]


def i1_conditional_edge(g: Graph) -> None:
    """† The unconditional-edge rule alone: the only edge into the pleura node gets a
    condition, with no bypass, so every path still assesses the pleura."""
    edge_of(g, "decide_lung_left", "assess_pleura")["condition"] = "any(e.concept=='LUNG_SPOT')"


def i1_coverage_list_changed(g: Graph) -> None:
    """The coverage list is fixed (§3.2): drop a region from it."""
    g["coverage_list"] = ["lung_right", "lung_left", "pleura"]


def i2_verifier_deleted(g: Graph) -> None:
    """† Delete the verifier."""
    drop_nodes(g, "verify")
    g["edges"].append(edge("decide_heart", "generate"))


def i2_verify_before_last_assess(g: Graph) -> None:
    """Verify before the heart is assessed, then report."""
    retarget(g, "decide_pleura", "assess_heart", "verify")
    retarget(g, "verify", "generate", "assess_heart")
    retarget(g, "decide_heart", "verify", "generate")


def i3_writer_given_image(g: Graph) -> None:
    """† Give the report writer the image (rejected when the file loads)."""
    find(g, "generate")["input"] = "full_image"


def i4_final_check_deleted(g: Graph) -> None:
    """No final check between the report and END."""
    drop_nodes(g, "final")
    g["edges"].append(edge("generate", "end"))


def i4_final_check_before_report(g: Graph) -> None:
    """A FINAL_CHECK before GENERATE_REPORT, which has no report to check (decision 0009
    amendment 2026-11-13). The final check after the report stays, so the path still has
    its whitelisted check after the report."""
    g["nodes"].append(node("final_early", "FINAL_CHECK", variant="F1_full"))
    retarget(g, "verify", "generate", "final_early")
    g["edges"].append(edge("final_early", "generate"))


def i4_variant_without_required_checks(g: Graph) -> None:
    """† A final-check variant without contradiction / negative-provenance checks."""
    find(g, "final")["variant"] = "F5_flag_only_no_provenance"


def i4_removed_variant_f2(g: Graph) -> None:
    """F2 (no regeneration, template fallback) is retired: with the report rendered in code
    it behaves exactly like F1 (spec v0.7.3 §2.2). The earlier valid fixture's ID."""
    find(g, "final")["variant"] = "F2_flag_only"


def i4_removed_variant_f4(g: Graph) -> None:
    """F4 (two regenerations) is retired, as F2 (spec v0.7.3 §2.2)."""
    find(g, "final")["variant"] = "F4_two_regenerations"


def i4_removed_variant_f3(g: Graph) -> None:
    """F3 (F1 without the laterality check) is removed from the whitelist: it behaved
    exactly like F1 (V7-5)."""
    find(g, "final")["variant"] = "F3_no_laterality"


def b1_unknown_relation(g: Graph) -> None:
    """Relation not in NEXT / TRIGGERS / OPTION."""
    edge_of(g, "verify", "generate")["relation"] = "FOLLOWS"


def b1_unknown_verifier_variant(g: Graph) -> None:
    """Verifier variant outside V1-V3."""
    find(g, "verify")["variant"] = "V4_majority_vote"


def b1_unknown_operation(g: Graph) -> None:
    """Operation other than vlm_query."""
    find(g, "assess_heart")["operation"] = "llm_query"


def b1_unknown_input(g: Graph) -> None:
    """Input name outside full_image / crop:right / crop:left."""
    find(g, "assess_heart")["input"] = "crop:upper"


def b1_unknown_node_type(g: Graph) -> None:
    """Node type outside the node library (rejected when the file loads)."""
    find(g, "quality")["type"] = "SUMMARIZE"


def b1_triggers_without_condition(g: Graph) -> None:
    """A TRIGGERS edge must have a condition."""
    del edge_of(g, "assess_lung_right", "zoom_lung_right")["condition"]


def b1_decide_two_next(g: Graph) -> None:
    """A DECIDE node with two NEXT edges: which one is `proceed`?"""
    g["edges"].append(edge("decide_lung_right", "zoom_lung_right"))


def b1_option_to_mandatory(g: Graph) -> None:
    """An OPTION edge to a node that is not optional (RECORD)."""
    g["nodes"].append(node("record_lung_left", "RECORD"))
    g["edges"] += [
        edge("decide_lung_left", "record_lung_left", "OPTION"),
        edge("record_lung_left", "assess_pleura"),
    ]


def b1_trigger_to_mandatory(g: Graph) -> None:
    """A TRIGGERS edge to a node that is not optional (RECORD)."""
    g["nodes"].append(node("record_lung_left", "RECORD"))
    g["edges"] += [
        edge("assess_lung_left", "record_lung_left", "TRIGGERS", condition=PROBE_CONDITION),
        edge("record_lung_left", "decide_lung_left"),
    ]


def b1_trigger_without_return(g: Graph) -> None:
    """A triggered ZOOM that does not return to where its ASSESS_REGION node continues."""
    retarget(g, "zoom_lung_right", "decide_lung_right", "assess_lung_left")


def b1_two_next_edges(g: Graph) -> None:
    """A node other than DECIDE with two unconditional NEXT edges: START also goes straight
    to the right lung, past the quality check (V7-3: every node but END has one NEXT)."""
    g["edges"].insert(1, edge("start", "assess_lung_right"))


def b1_assess_max_calls_not_two(g: Graph) -> None:
    """An ASSESS_REGION node allowed two stricter retries (V7-3: max_calls is 2)."""
    find(g, "assess_heart")["max_calls"] = 3


def b2_dangling_target(g: Graph) -> None:
    """An edge to a node that does not exist."""
    g["edges"].append(edge("assess_pleura", "zoom_missing", "TRIGGERS", condition=PROBE_CONDITION))


def b2_unreachable_node(g: Graph) -> None:
    """A node no path from START reaches."""
    g["nodes"].append(node("orphan_record", "RECORD"))
    g["edges"].append(edge("orphan_record", "verify"))


def b2_dead_end(g: Graph) -> None:
    """Nodes with no path to END: an advised ZOOM whose NEXT edge enters a DECIDE node that
    only leads back to it. Every node but END has one NEXT edge (B1), so a dead end is a
    closed loop."""
    g["nodes"] += [
        node("zoom_dead", "ZOOM", crop="crop:right", concept="AIR_LEAK"),
        node("decide_dead", "DECIDE"),
    ]
    g["edges"] += [
        edge("decide_lung_right", "zoom_dead", "OPTION"),
        edge("zoom_dead", "decide_dead"),
        edge("decide_dead", "zoom_dead"),
    ]


def b2_missing_end(g: Graph) -> None:
    """No END node; the final check's NEXT edge is left dangling (path checks are then
    skipped, not failed)."""
    g["nodes"] = [n for n in g["nodes"] if n["id"] != "end"]


def b3_zoom_after_verify(g: Graph) -> None:
    """An optional node on an edge leaving VERIFY_EVIDENCE."""
    g["nodes"].append(node("zoom_late", "ZOOM", crop="crop:left", concept="AIR_LEAK"))
    retarget(g, "verify", "generate", "zoom_late")
    g["edges"].append(edge("zoom_late", "generate"))


def b4_cycle_through_mandatory(g: Graph) -> None:
    """A cycle back into ASSESS_REGION: the advised PROBE returns to the pleura read."""
    retarget(g, "probe_pleura", "decide_pleura", "assess_pleura")


def b4_max_revisits_two(g: Graph) -> None:
    """max_revisits_per_node above 1."""
    g["cycle_policy"]["max_revisits_per_node"] = 2


def b4_cycles_not_allowed(g: Graph) -> None:
    """The backbone's PROBE loop while allow_cycles is false."""
    g["cycle_policy"]["allow_cycles"] = False


def b5_cap_too_low(g: Graph) -> None:
    """Call cap below the worst case (18)."""
    g["budget"]["max_calls"] = 17


def b5_placeholder_cap(g: Graph) -> None:
    """Call cap still the unresolved placeholder."""
    g["budget"]["max_calls"] = "<set from P0>"


def b5_reserve_differs(g: Graph) -> None:
    """A recorded reserve that is not the reserve at START (12; computed 13; V7-13)."""
    g["budget"]["reserved_for_guaranteed"] = 12


def b5_placeholder_reserve(g: Graph) -> None:
    """The reserve still the §3.1 placeholder instead of the computed value (V7-13)."""
    g["budget"]["reserved_for_guaranteed"] = "<computed>"


def b6_condition_syntax(g: Graph) -> None:
    """A condition that does not parse."""
    edge_of(g, "assess_lung_right", "zoom_lung_right")["condition"] = "any(e.concept=='AIR_LEAK'"


def b6_unknown_source_node(g: Graph) -> None:
    """A condition naming a source_node that is not in the graph."""
    edge_of(g, "decide_pleura", "probe_pleura")["condition"] = (
        "any(e.source_node=='assess_nowhere')"
    )


def b7_template_missing(g: Graph) -> None:
    """A prompt template not in the library."""
    find(g, "assess_heart")["prompt_template"] = "assess_region:heart_v9"


def b7_crop_side_not_allowed(g: Graph) -> None:
    """A left crop on a right-only region."""
    find(g, "assess_lung_right")["input"] = "crop:left"


def b7_template_of_other_region(g: Graph) -> None:
    """A template of the library that asks another region's questions (V7-3: the template
    names the node's own covers and input)."""
    find(g, "assess_heart")["prompt_template"] = "assess_region:pleura"


def b7_output_schema_mismatch(g: Graph) -> None:
    """An output schema ID that does not match covers."""
    find(g, "assess_heart")["output_schema"] = "region_findings_v2:heart+pleura"


def b8_numeric_prior(g: Graph) -> None:
    """Edge text with a numeric prior."""
    set_guidance(g, "Re-examine the right lung for air leak; 30% of reads miss it.")


def b8_study_id(g: Graph) -> None:
    """Edge text with a study ID."""
    edge_of(g, "assess_lung_right", "zoom_lung_right")["pitfalls"] = (
        "Do not copy the pattern from study 4417203."
    )


def b8_prevalence(g: Graph) -> None:
    """Edge text with presence/prevalence wording."""
    set_guidance(g, "Air leak is usually present at the right apex; re-examine it.")


def b8_cooccurrence(g: Graph) -> None:
    """Edge text with a co-occurrence rule between two findings."""
    set_guidance(g, "Pleural fluid is associated with air leak; re-examine both.")


def b8_inactive_finding_term(g: Graph) -> None:
    """Edge text using a synonym of a non-active concept (OLD_SCAR)."""
    set_guidance(g, "Re-examine the right lung for scarring on the right crop.")


def b8_blockable_term(g: Graph) -> None:
    """Edge text using a blockable term of an excluded concept (CHEST_INFECTION, which has
    no display name or synonym; V7-9, V72-3)."""
    set_guidance(g, "Re-examine the right lung for infection on the right crop.")


def b9_inactive_concept_in_condition(g: Graph) -> None:
    """A condition referencing a vocabulary concept that is not active."""
    edge_of(g, "assess_lung_right", "zoom_lung_right")["condition"] = (
        "any(e.concept=='OLD_SCAR' and e.assertion=='indeterminate')"
    )


def b9_unknown_concept_in_condition(g: Graph) -> None:
    """† A condition referencing a concept that is not in the vocabulary at all."""
    edge_of(g, "assess_lung_right", "zoom_lung_right")["condition"] = (
        "any(e.concept=='HIDDEN_MASS' and e.assertion=='indeterminate')"
    )


def b9_inactive_zoom_concept(g: Graph) -> None:
    """A ZOOM targeting a concept that is not active."""
    find(g, "zoom_lung_right")["concept"] = "OLD_SCAR"


def b9_inactive_concept_in_text(g: Graph) -> None:
    """Edge text naming a concept ID that is not active."""
    set_guidance(g, "Re-examine the right lung for OLD_SCAR on the right crop.")


def b9_unknown_concept_in_text(g: Graph) -> None:
    """Edge text naming a concept ID the vocabulary does not have."""
    set_guidance(g, "Re-examine the right lung for HIDDEN_MASS on the right crop.")


def b9_second_read_without_concepts(g: Graph) -> None:
    """A SECOND_READ that names no target concept (decision 0019)."""
    add_second_read(g, [])


def b9_inactive_second_read_concept(g: Graph) -> None:
    """A SECOND_READ targeting a concept the vocabulary does not have."""
    add_second_read(g, ["HIDDEN_MASS"])


def b9_second_read_concept_not_in_classifier_table(g: Graph) -> None:
    """A SECOND_READ at the pleura targeting AIR_LEAK: active and asked there, but no row of
    the fixture classifier table maps to it."""
    add_second_read(g, ["AIR_LEAK"], after="decide_pleura")


def b9_second_read_concept_not_asked_where_it_hangs_off(g: Graph) -> None:
    """A SECOND_READ at the heart targeting PLEURAL_FLUID, which the heart does not ask."""
    add_second_read(g, ["PLEURAL_FLUID"])


def b9_vocabulary_hash_mismatch(g: Graph) -> None:
    """A recorded vocabulary hash that does not match validator.yaml."""
    g["vocabulary_sha256"] = "0" * 64


INVALID: dict[str, Change] = {
    "I1_region_deleted": i1_region_deleted,
    "I1_conditional_assess": i1_conditional_assess,
    "I1_conditional_edge": i1_conditional_edge,
    "I1_coverage_list_changed": i1_coverage_list_changed,
    "I2_verifier_deleted": i2_verifier_deleted,
    "I2_verify_before_last_assess": i2_verify_before_last_assess,
    "I3_writer_given_image": i3_writer_given_image,
    "I4_final_check_deleted": i4_final_check_deleted,
    "I4_final_check_before_report": i4_final_check_before_report,
    "I4_variant_without_required_checks": i4_variant_without_required_checks,
    "I4_removed_variant_f3": i4_removed_variant_f3,
    "I4_removed_variant_f2": i4_removed_variant_f2,
    "I4_removed_variant_f4": i4_removed_variant_f4,
    "B1_unknown_relation": b1_unknown_relation,
    "B1_unknown_verifier_variant": b1_unknown_verifier_variant,
    "B1_unknown_operation": b1_unknown_operation,
    "B1_unknown_input": b1_unknown_input,
    "B1_unknown_node_type": b1_unknown_node_type,
    "B1_triggers_without_condition": b1_triggers_without_condition,
    "B1_decide_two_next": b1_decide_two_next,
    "B1_option_to_mandatory": b1_option_to_mandatory,
    "B1_trigger_to_mandatory": b1_trigger_to_mandatory,
    "B1_trigger_without_return": b1_trigger_without_return,
    "B1_two_next_edges": b1_two_next_edges,
    "B1_assess_max_calls_not_two": b1_assess_max_calls_not_two,
    "B2_dangling_target": b2_dangling_target,
    "B2_unreachable_node": b2_unreachable_node,
    "B2_dead_end": b2_dead_end,
    "B2_missing_end": b2_missing_end,
    "B3_zoom_after_verify": b3_zoom_after_verify,
    "B4_cycle_through_mandatory": b4_cycle_through_mandatory,
    "B4_max_revisits_two": b4_max_revisits_two,
    "B4_cycles_not_allowed": b4_cycles_not_allowed,
    "B5_cap_too_low": b5_cap_too_low,
    "B5_placeholder_cap": b5_placeholder_cap,
    "B5_reserve_differs": b5_reserve_differs,
    "B5_placeholder_reserve": b5_placeholder_reserve,
    "B6_condition_syntax": b6_condition_syntax,
    "B6_unknown_source_node": b6_unknown_source_node,
    "B7_template_missing": b7_template_missing,
    "B7_crop_side_not_allowed": b7_crop_side_not_allowed,
    "B7_template_of_other_region": b7_template_of_other_region,
    "B7_output_schema_mismatch": b7_output_schema_mismatch,
    "B8_numeric_prior": b8_numeric_prior,
    "B8_study_id": b8_study_id,
    "B8_prevalence": b8_prevalence,
    "B8_cooccurrence": b8_cooccurrence,
    "B8_inactive_finding_term": b8_inactive_finding_term,
    "B8_blockable_term": b8_blockable_term,
    "B9_inactive_concept_in_condition": b9_inactive_concept_in_condition,
    "B9_unknown_concept_in_condition": b9_unknown_concept_in_condition,
    "B9_inactive_zoom_concept": b9_inactive_zoom_concept,
    "B9_inactive_concept_in_text": b9_inactive_concept_in_text,
    "B9_unknown_concept_in_text": b9_unknown_concept_in_text,
    "B9_vocabulary_hash_mismatch": b9_vocabulary_hash_mismatch,
    "B9_second_read_without_concepts": b9_second_read_without_concepts,
    "B9_inactive_second_read_concept": b9_inactive_second_read_concept,
    "B9_second_read_concept_not_in_classifier_table": (
        b9_second_read_concept_not_in_classifier_table
    ),
    "B9_second_read_concept_not_asked_where_it_hangs_off": (
        b9_second_read_concept_not_asked_where_it_hangs_off
    ),
}
# B1: not valid JSON at all (the backbone cut in half).
INVALID_JSON = "B1_invalid_json"


# ---------------------------------------------------------------------------------------
# writing
# ---------------------------------------------------------------------------------------


def _encode(data: Graph) -> bytes:
    text = json.dumps(data, sort_keys=True, indent=2, separators=(",", ": "), ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def build(out: Path) -> list[Path]:
    """Write every fixture under `out/valid/` and `out/invalid/`; return the written paths."""
    (out / "valid").mkdir(parents=True, exist_ok=True)
    (out / "invalid").mkdir(parents=True, exist_ok=True)
    vocabulary = load_vocabulary(VOCAB_FILE)
    fallback = _reserve(backbone(), vocabulary)
    assert fallback is not None
    written: list[Path] = []
    for name, change in VALID.items():
        g = copy.deepcopy(backbone())
        g["graph_id"] = name.replace("_", "-")
        if change is not None:
            change(g)
        _write_reserve(g, vocabulary, fallback)
        written.append(_write(out / "valid" / f"{name}.json", _encode(g)))
    for name, change in INVALID.items():
        g = copy.deepcopy(backbone())
        g["graph_id"] = name.lower().replace("_", "-")
        change(g)
        _write_reserve(g, vocabulary, fallback)
        written.append(_write(out / "invalid" / f"{name}.json", _encode(g)))
    g = backbone()
    _write_reserve(g, vocabulary, fallback)
    whole = json.dumps(g, sort_keys=True, indent=2) + "\n"
    half = whole[: len(whole) // 2].encode("utf-8")
    written.append(_write(out / "invalid" / f"{INVALID_JSON}.json", half))
    return written


def _reserve(g: Graph, vocabulary: Vocabulary) -> int | None:
    """The executor's reserve at START, or None for a graph it cannot build (an unknown node
    type, no START, a dangling edge, ...)."""
    data = copy.deepcopy(g)
    data["budget"]["reserved_for_guaranteed"] = 0  # any integer: the reserve is computed
    try:
        return reserve_at_start(GraphModel.model_validate(data), vocabulary)
    except ValidationError:
        return None


def _write_reserve(g: Graph, vocabulary: Vocabulary, fallback: int) -> None:
    """V7-13: the builder writes the reserve at START. A graph without one (which B5 cannot
    check either) keeps the backbone's."""
    if g["budget"]["reserved_for_guaranteed"] is COMPUTED:
        reserve = _reserve(g, vocabulary)
        g["budget"]["reserved_for_guaranteed"] = fallback if reserve is None else reserve


def _write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


if __name__ == "__main__":
    paths = build(HERE)
    print(f"wrote {len(paths)} fixtures under {HERE}")
