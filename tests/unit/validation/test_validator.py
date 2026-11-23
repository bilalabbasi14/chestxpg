"""Validator behaviour beyond the fixture matrix (spec §3.4, §3.2, §7.4; decision 0009)."""

import json
from typing import Any

import pytest
import yaml

from chestxpg.executor import reserve_at_start
from chestxpg.validation import CheckFailure, CheckId, ValidationResult, validate, validate_file
from chestxpg.vocab import Vocabulary
from tests.unit.validation.conftest import (
    INVALID_DIR,
    VALID_DIR,
    VALID_GRAPHS,
    VOCAB_PATH,
    backbone_data,
    failed_checks,
    find_edge,
    find_node,
    graph_from,
    own_reserve,
)

C = CheckId
ZOOM_EDGE = ("assess_lung_right", "zoom_lung_right")


def _validate(
    data: dict[str, Any], vocab: Vocabulary, templates: frozenset[str], **kw: Any
) -> ValidationResult:
    return validate(graph_from(data), vocab, templates, **kw)


def _capped(data: dict[str, Any], vocab: Vocabulary, cap: int) -> dict[str, Any]:
    """`data` with call cap `cap` and the graph's own reserve at START (V7-13), so that
    only the cap can fail B5."""
    data["budget"]["max_calls"] = cap
    return own_reserve(data, vocab)


def _with_guidance(text: str) -> dict[str, Any]:
    data = backbone_data()
    find_edge(data, *ZOOM_EDGE)["guidance"] = text
    return data


# ---------------------------------------------------------------------------
# result object
# ---------------------------------------------------------------------------


def test_ok_reflects_failures() -> None:
    assert ValidationResult(failed=[]).ok is True
    assert ValidationResult(failed=[CheckFailure(check=C.B1, message="x")]).ok is False


def test_collects_all_failures_not_just_the_first(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    find_edge(data, "start", "quality")["relation"] = "FOLLOWS"  # B1
    find_edge(data, *ZOOM_EDGE)["guidance"] = "Air leak shows in 30% of reads."  # B8
    find_node(data, "final")["variant"] = "F5_no_provenance"  # I4
    own_reserve(data, vocab)  # an unknown variant costs the most, which moves the reserve

    assert failed_checks(_validate(data, vocab, templates)) == {C.B1, C.B8, C.I4}


def test_skipped_checks_are_reported_as_skipped(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """Without one START and one END the path checks cannot run; they are listed, not passed."""
    result = validate_file(INVALID_DIR / "B2_missing_end.json", vocab, templates)

    assert failed_checks(result) == {C.B2}
    assert {s.check for s in result.skipped} == {C.I1, C.I2, C.I4, C.B5}
    assert all(s.reason for s in result.skipped)
    assert not result.ok


def test_failure_locations_name_the_node_or_edge(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    find_node(data, "assess_heart")["prompt_template"] = "assess_region:nowhere"
    find_edge(data, "verify", "generate")["relation"] = "FOLLOWS"
    result = _validate(data, vocab, templates)

    locations = {(f.check, f.location) for f in result.failed}
    assert (C.B7, "node:assess_heart") in locations
    assert (C.B1, "edge:verify->generate") in locations


@pytest.mark.parametrize(
    "variant",
    ["F3", "F3_no_laterality", "F2", "F2_flag_only", "F4", "F4_two_regenerations"],
)
def test_removed_variants_fail_i4(
    vocab: Vocabulary, templates: frozenset[str], variant: str
) -> None:
    """The whitelist is F1 alone. V7-5: F3 behaved exactly like F1. Spec v0.7.3 §2.2: with
    the report rendered in code, F2 and F4 behave exactly like F1 too (C.6 statement 4)."""
    data = backbone_data()
    find_node(data, "final")["variant"] = variant
    own_reserve(data, vocab)  # an unknown variant costs the most, which moves the reserve

    failed = _validate(data, vocab, templates).failed
    assert {f.check for f in failed} == {C.I4}  # the variant, and the path it leaves unchecked
    (at_node,) = [f for f in failed if f.location == "node:final"]
    assert "whitelist F1" in at_node.message


def test_a_final_check_before_the_report_fails_i4(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """I4 (decision 0009 amendment 2026-11-13): on every START->END path, every FINAL_CHECK
    comes after a GENERATE_REPORT. One before it has no report to check, even when a
    whitelisted one follows the report."""
    result = validate_file(INVALID_DIR / "I4_final_check_before_report.json", vocab, templates)

    (failure,) = result.failed
    assert failure.check is C.I4
    assert failure.location == "node:final_early"
    assert failure.message.startswith("FINAL_CHECK 'final_early' before any GENERATE_REPORT")
    assert "verify -> final_early -> generate" in failure.message


def test_a_final_check_on_a_path_without_a_report_fails_i4_as_well_as_i2(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    data["nodes"] = [n for n in data["nodes"] if n["id"] != "generate"]
    data["edges"] = [e for e in data["edges"] if e["source"] != "generate"]
    find_edge(data, "verify", "generate")["target"] = "final"
    own_reserve(data, vocab)

    failed = _validate(data, vocab, templates).failed

    assert {f.check for f in failed} == {C.I2, C.I4}
    (i4,) = [f for f in failed if f.check is C.I4]
    assert i4.location == "node:final"


def test_the_backbone_s_final_check_follows_its_report(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    assert C.I4 not in failed_checks(_validate(backbone_data(), vocab, templates))


def test_i3_cannot_fire_for_a_model_valid_graph(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """The schema has no image field for GENERATE_REPORT; I3 fires via validate_file only."""
    assert C.I3 not in failed_checks(_validate(backbone_data(), vocab, templates))


# ---------------------------------------------------------------------------
# B5 worst-case calls (cost table, decision 0009)
# ---------------------------------------------------------------------------
# backbone worst walk: QC 1 + 4 x ASSESS 2 + ZOOM 1 + DECIDE 2 x 2 (only decide_pleura has an
# OPTION edge; visited twice, once around the PROBE loop) + PROBE 3 + VERIFY 0 + GENERATE 0
# + FINAL_CHECK F1 0 = 17 (the report is rendered in code, spec v0.7.3 §2.3; the final check
# and the verifier make no model call, researcher decisions 2026-11-19 and 2026-11-23)


@pytest.mark.parametrize(
    ("edit", "worst"),
    [
        (lambda d: None, 17),
        (lambda d: find_node(d, "probe_pleura").update(k=5), 19),
        (lambda d: find_node(d, "assess_heart").update(max_calls=4), 19),
    ],
    ids=["backbone-F1", "probe-k5", "assess-max-calls-4"],
)
def test_call_cap_boundary_is_the_worst_case_walk(
    vocab: Vocabulary, templates: frozenset[str], edit: Any, worst: int
) -> None:
    data = backbone_data()
    edit(data)
    assert C.B5 not in failed_checks(_validate(_capped(data, vocab, worst), vocab, templates))
    assert C.B5 in failed_checks(_validate(_capped(data, vocab, worst - 1), vocab, templates))


def test_merged_and_split_graphs_count_their_own_nodes(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    for name, worst in [("merged_lungs", 15), ("split_pleura", 19)]:
        path = VALID_DIR / f"{name}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        capped = _capped(data, vocab, worst)
        assert C.B5 not in failed_checks(_validate(capped, vocab, templates)), name
        capped = _capped(data, vocab, worst - 1)
        assert C.B5 in failed_checks(_validate(capped, vocab, templates)), name


def test_decide_without_option_edges_costs_nothing(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """0009 amendment: a DECIDE with no OPTION edge only ever proceeds (§4.3), so it makes
    no guidance or controller call; one OPTION edge makes it cost 2."""
    data = backbone_data()
    data["nodes"].append({**find_node(data, "probe_pleura"), "id": "probe_heart"})
    data["edges"] += [
        {"source": "decide_heart", "target": "probe_heart", "relation": "OPTION"},
        {"source": "probe_heart", "target": "decide_heart", "relation": "NEXT"},
    ]
    worst = 17 + 2 * 2 + 3  # decide_heart now calls, twice around its PROBE loop (k = 3)
    assert C.B5 not in failed_checks(_validate(_capped(data, vocab, worst), vocab, templates))
    assert C.B5 in failed_checks(_validate(_capped(data, vocab, worst - 1), vocab, templates))


@pytest.mark.parametrize("n_triggers", [1, 2, 4])
def test_every_triggered_side_trip_counts_in_the_worst_case(
    vocab: Vocabulary, templates: frozenset[str], n_triggers: int
) -> None:
    """0009 amendment: the executor fires every true trigger (§4.3; decision 0007), so B5
    adds the cost of all TRIGGERS targets of an ASSESS_REGION node instead of branching."""
    data = backbone_data()
    zoom = find_node(data, "zoom_lung_right")
    for i in range(1, n_triggers):
        data["nodes"].append({**zoom, "id": f"zoom_lung_right_{i}"})
        data["edges"] += [
            {**find_edge(data, *ZOOM_EDGE), "target": f"zoom_lung_right_{i}"},
            {"source": f"zoom_lung_right_{i}", "target": "decide_lung_right", "relation": "NEXT"},
        ]
    worst = 16 + n_triggers  # backbone 17 counts one ZOOM (1 call)
    assert C.B5 not in failed_checks(_validate(_capped(data, vocab, worst), vocab, templates))
    assert C.B5 in failed_checks(_validate(_capped(data, vocab, worst - 1), vocab, templates))


def test_walk_limit_fails_b5_instead_of_guessing(
    vocab: Vocabulary, templates: frozenset[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from chestxpg.validation import _rules

    monkeypatch.setattr(_rules, "MAX_WALKS", 5)
    result = _validate(backbone_data(), vocab, templates)

    assert failed_checks(result) == {C.B5}
    assert any("not computable" in f.message for f in result.failed)


# ---------------------------------------------------------------------------
# B5 reserve at START (V7-13)
# ---------------------------------------------------------------------------
# backbone reserve: 4 x ASSESS 2 + VERIFY 0 + GENERATE 0 + FINAL_CHECK F1 0 = 8


@pytest.mark.parametrize("name", VALID_GRAPHS)
def test_builder_writes_the_executors_reserve_at_start(vocab: Vocabulary, name: str) -> None:
    """V7-13: the graph keeps a reviewable reserve, written by the builder."""
    graph = graph_from(json.loads((VALID_DIR / f"{name}.json").read_text(encoding="utf-8")))

    assert graph.budget.reserved_for_guaranteed == reserve_at_start(graph, vocab)


def test_reserve_counts_only_guaranteed_nodes(vocab: Vocabulary) -> None:
    """QUALITY_CHECK, DECIDE and optional nodes are not reserved (§4.3): the backbone holds
    8. VERIFY_EVIDENCE, GENERATE_REPORT and FINAL_CHECK cost nothing (spec v0.7.3 §2.3;
    researcher decisions 2026-11-19 and 2026-11-23); a retired variant costs what F1 does,
    and fails I4."""
    assert reserve_at_start(graph_from(backbone_data()), vocab) == 4 * 2 + 0 + 0 + 0 == 8
    for variant in ("F2_flag_only", "F4_two_regenerations"):
        data = backbone_data()
        find_node(data, "final")["variant"] = variant
        assert reserve_at_start(graph_from(data), vocab) == 8, variant


@pytest.mark.parametrize("reserved", [0, 7, 9])
def test_reserve_other_than_the_computed_value_fails_b5(
    vocab: Vocabulary, templates: frozenset[str], reserved: int
) -> None:
    """Draft or not, a recorded reserve that is not the computed one fails (V7-13)."""
    data = backbone_data()
    data["budget"]["reserved_for_guaranteed"] = reserved

    failed = _validate(data, vocab, templates).failed
    assert [(f.check, f.message) for f in failed] == [
        (C.B5, f"reserved_for_guaranteed is {reserved}; the reserve at START is 8 calls")
    ]


def test_placeholder_reserve_fails_b5(vocab: Vocabulary, templates: frozenset[str]) -> None:
    data = backbone_data()
    data["budget"]["reserved_for_guaranteed"] = "<computed>"

    failed = _validate(data, vocab, templates).failed
    assert [(f.check, f.message) for f in failed] == [
        (
            C.B5,
            "reserved_for_guaranteed is the placeholder '<computed>'; "
            "the reserve at START is 8 calls",
        )
    ]


def test_placeholder_reserve_fails_b5_without_paths(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """Without a START->END path the reserve is not computed, but a placeholder still fails
    (as the call cap does)."""
    data = backbone_data()
    data["edges"] = [e for e in data["edges"] if e["target"] != "end"]
    data["budget"]["reserved_for_guaranteed"] = "<computed>"

    b5 = [f.message for f in _validate(data, vocab, templates).failed if f.check is C.B5]
    assert b5 == ["reserved_for_guaranteed is the placeholder '<computed>'"]


# ---------------------------------------------------------------------------
# B9 vocabulary hash (require_vocabulary_hash)
# ---------------------------------------------------------------------------


def test_missing_vocabulary_hash_passes_unless_required(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    data["vocabulary_sha256"] = None

    assert _validate(data, vocab, templates).ok
    required = _validate(data, vocab, templates, require_vocabulary_hash=True)
    assert failed_checks(required) == {C.B9}


def test_set_hash_is_always_compared(vocab: Vocabulary, templates: frozenset[str]) -> None:
    data = backbone_data()
    data["vocabulary_sha256"] = "f" * 64

    assert failed_checks(_validate(data, vocab, templates)) == {C.B9}


def test_hash_cannot_be_verified_without_vocabulary_file_bytes(
    templates: frozenset[str],
) -> None:
    from_mapping = Vocabulary(yaml.safe_load(VOCAB_PATH.read_text(encoding="utf-8")))

    result = _validate(backbone_data(), from_mapping, templates)
    assert failed_checks(result) == {C.B9}
    assert any("cannot verify" in f.message for f in result.failed)


# ---------------------------------------------------------------------------
# B9 concept IDs in edge text (decision 0009, Q6h)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Use ZOOM before DECIDE when TRIGGERS fire.",  # node types and relations
        "Prefer ASSESS_REGION and GENERATE_REPORT order; switch V1 to V2 only after F2.",
        "Re-examine the right lung for AIR_LEAK on the right crop.",  # active concept ID
        "Re-examine NEXT and OPTION edges; OTHER entries stay as recorded.",
    ],
)
def test_allowed_identifiers_in_edge_text(
    vocab: Vocabulary, templates: frozenset[str], text: str
) -> None:
    assert _validate(_with_guidance(text), vocab, templates).ok


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("Re-examine the right lung for OLD_SCAR.", "OLD_SCAR"),  # in vocabulary, not active
        ("Re-examine the right lung for CHEST_INFECTION.", "CHEST_INFECTION"),
        ("Re-examine the right lung for HIDDEN_MASS.", "HIDDEN_MASS"),  # unknown concept
    ],
)
def test_concept_ids_in_edge_text_must_be_active(
    vocab: Vocabulary, templates: frozenset[str], text: str, fragment: str
) -> None:
    result = _validate(_with_guidance(text), vocab, templates)

    assert failed_checks(result) == {C.B9}
    assert any(fragment in f.message for f in result.failed)


# ---------------------------------------------------------------------------
# B8 draft linter (§7.4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Re-examine the pleura for pleural fluid using the zoom crop.",  # §7.4 template shape
        "Do not change the side unless an independent source agrees.",
        "If the right lung read is uncertain, prefer a repeated read.",
        "Re-examine the heart for big heart before recording.",
    ],
)
def test_clean_edge_text_passes_the_linter(
    vocab: Vocabulary, templates: frozenset[str], text: str
) -> None:
    assert C.B8 not in failed_checks(_validate(_with_guidance(text), vocab, templates))


@pytest.mark.parametrize(
    "text",
    [
        "Air leak is missed in 30% of reads.",  # numeric prior
        "Re-examine twice; one in five reads miss air leak.",  # spelled-out prior
        "Copy the read from study 4417203.",  # study-ID pattern
        "Compare with case 12 first.",
        "Check the hash 9f8e7d6c5b4a before reading.",
        "Air leak is usually present at the right apex.",  # presence / prevalence
        "Most patients have pleural fluid after surgery.",
        "Pleural fluid is associated with air leak.",  # co-occurrence
        "When pleural fluid is seen, expect a big heart.",
        "Re-examine the right lung for old scar.",  # non-active display name
        "Re-examine the right lung for scarring.",  # non-active synonym
    ],
)
def test_blocked_edge_text_fails_b8(
    vocab: Vocabulary, templates: frozenset[str], text: str
) -> None:
    assert failed_checks(_validate(_with_guidance(text), vocab, templates)) == {C.B8}


@pytest.mark.parametrize(
    ("text", "term"),
    [
        ("Re-examine the right lung for infection on the right crop.", "infection"),
        ("Re-examine the right lung for chest infection.", "chest infection"),
        ("If the right lung read is unremarkable, proceed.", "unremarkable"),
        ("Record No finding only after every region is read.", "no finding"),
    ],
)
def test_blockable_term_of_an_excluded_or_derived_concept_fails_b8(
    vocab: Vocabulary, templates: frozenset[str], text: str, term: str
) -> None:
    """V7-9, V72-3: excluded and derived concepts are never written, and the linter is the
    only control on edge text, so their blockable terms are blocked there too (any case,
    as a whole word or phrase)."""
    failed = _validate(_with_guidance(text), vocab, templates).failed

    assert {f.check for f in failed} == {C.B8}
    assert any(repr(term) in f.message for f in failed), failed


def test_blockable_term_in_pitfalls_fails_b8(vocab: Vocabulary, templates: frozenset[str]) -> None:
    data = backbone_data()
    find_edge(data, *ZOOM_EDGE)["pitfalls"] = "Do not record nothing found for a hedged read."

    assert failed_checks(_validate(data, vocab, templates)) == {C.B8}


@pytest.mark.parametrize(
    "text",
    [
        "Re-examine the right lung for infectious-looking air leak.",  # inside another word
        "Do not change the side unless an independent source agrees.",  # "no" is not a term
    ],
)
def test_blockable_terms_match_whole_words_only(
    vocab: Vocabulary, templates: frozenset[str], text: str
) -> None:
    assert C.B8 not in failed_checks(_validate(_with_guidance(text), vocab, templates))


def test_pitfalls_text_is_linted_too(vocab: Vocabulary, templates: frozenset[str]) -> None:
    data = backbone_data()
    find_edge(data, *ZOOM_EDGE)["pitfalls"] = "Air leak is usually present here."

    assert failed_checks(_validate(data, vocab, templates)) == {C.B8}


def test_dev_text_overlap_of_eight_tokens_fails_b8(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    # backbone guidance: "Re-examine the right lung for air leak on the right crop ..."
    eight = ["Findings: the right lung for air leak on the scan."]
    seven = ["Findings: the right lung for air leak on."]

    assert C.B8 in failed_checks(_validate(backbone_data(), vocab, templates, dev_texts=eight))
    assert C.B8 not in failed_checks(_validate(backbone_data(), vocab, templates, dev_texts=seven))


# ---------------------------------------------------------------------------
# I3 via validate_file; path checks with no START->END path
# ---------------------------------------------------------------------------


def test_report_input_plus_other_load_error_reports_i3_and_b1(
    tmp_path: Any, vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    find_node(data, "generate")["input"] = "full_image"  # I3
    find_node(data, "quality")["colour"] = "red"  # unknown field elsewhere: B1
    path = tmp_path / "g.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    assert failed_checks(validate_file(path, vocab, templates)) == {C.I3, C.B1}


def test_report_input_alone_still_validates_the_rest_of_the_graph(
    tmp_path: Any, vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    find_node(data, "final")["variant"] = "F5_no_provenance"  # I4, found after stripping
    own_reserve(data, vocab)  # an unknown variant costs the most, which moves the reserve
    find_node(data, "generate")["input"] = "full_image"  # I3
    path = tmp_path / "g.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    result = validate_file(path, vocab, templates)
    assert failed_checks(result) == {C.I3, C.I4}
    assert any(f.location == "node:generate" for f in result.failed if f.check is C.I3)


def test_path_checks_are_skipped_when_no_start_to_end_path_exists(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    data = backbone_data()
    data["edges"] = [e for e in data["edges"] if e["target"] != "end"]

    result = _validate(data, vocab, templates)
    assert C.B2 in failed_checks(result)
    assert {s.check for s in result.skipped} >= {C.I1, C.I2, C.I4}
    assert not result.ok


# ---------------------------------------------------------------------------
# B1 NEXT edges and ASSESS_REGION max_calls; B7 template naming (V7-3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("start", "assess_lung_right"),
        ("assess_heart", "verify"),
        ("verify", "final"),
    ],
)
def test_a_second_next_edge_fails_b1_at_its_node(
    vocab: Vocabulary, templates: frozenset[str], source: str, target: str
) -> None:
    """Every node except END has exactly one NEXT edge (V7-3): with two, the executor could
    not choose where to continue."""
    data = backbone_data()
    data["edges"].append({"source": source, "target": target, "relation": "NEXT"})

    failed = _validate(data, vocab, templates).failed
    assert any(
        f.check is C.B1 and f.location == f"node:{source}" and "one NEXT edge" in f.message
        for f in failed
    ), failed


def test_a_node_without_a_next_edge_fails_b1(vocab: Vocabulary, templates: frozenset[str]) -> None:
    data = backbone_data()
    data["edges"] = [e for e in data["edges"] if (e["source"], e["target"]) != ("final", "end")]

    failed = _validate(data, vocab, templates).failed
    assert any(
        f.check is C.B1 and f.location == "node:final" and "has 0" in f.message for f in failed
    ), failed


def test_end_needs_no_next_edge(vocab: Vocabulary, templates: frozenset[str]) -> None:
    assert C.B1 not in failed_checks(_validate(backbone_data(), vocab, templates))


@pytest.mark.parametrize("max_calls", [1, 3, 4])
def test_assess_region_max_calls_other_than_two_fails_b1(
    vocab: Vocabulary, templates: frozenset[str], max_calls: int
) -> None:
    """One call plus one stricter retry (§3.2, V7-3): the retry count is part of the shared
    procedure, not something a graph can change."""
    data = backbone_data()
    find_node(data, "assess_heart")["max_calls"] = max_calls

    failed = _validate(data, vocab, templates).failed
    assert [(f.check, f.location) for f in failed if f.check is C.B1] == [
        (C.B1, "node:assess_heart")
    ]


# every ID below is in the library, so only the naming rule can fail
NAMING_TEMPLATES = frozenset(
    {"assess_region:heart:strict", "assess_region:pleura", "assess_region:pleura:crop_right"}
)


@pytest.mark.parametrize(
    ("node_id", "fields", "expected"),
    [
        ("assess_heart", {"prompt_template": "assess_region:pleura"}, "assess_region:heart"),
        ("assess_heart", {"prompt_template": "assess_region:heart:strict"}, "assess_region:heart"),
        (
            "assess_pleura",
            {"prompt_template": "assess_region:pleura:crop_right"},
            "assess_region:pleura",
        ),
        ("assess_pleura", {"input": "crop:right"}, "assess_region:pleura:crop_right"),
        (
            "assess_pleura",
            {"input": "crop:left", "prompt_template": "assess_region:pleura:crop_right"},
            "assess_region:pleura:crop_left",
        ),
    ],
    ids=["other-region", "strict-retry", "crop-not-read", "crop-read", "other-side-crop"],
)
def test_template_not_naming_the_nodes_covers_and_input_fails_b7(
    vocab: Vocabulary,
    templates: frozenset[str],
    node_id: str,
    fields: dict[str, str],
    expected: str,
) -> None:
    """B7 (V7-3): the template is assess_region:<covers joined by +>[:crop_<side>], so a node
    cannot query another question set while appearing valid."""
    data = backbone_data()
    find_node(data, node_id).update(fields)

    failed = _validate(data, vocab, templates | NAMING_TEMPLATES).failed
    assert any(
        f.check is C.B7 and f.location == f"node:{node_id}" and repr(expected) in f.message
        for f in failed
    ), failed


# ---------------------------------------------------------------------------
# B4 rule without a one-check fixture (decision 0009 amendment)
# ---------------------------------------------------------------------------


@pytest.mark.integrity
def test_cycle_of_decide_and_record_only_fails_b4(
    vocab: Vocabulary, templates: frozenset[str]
) -> None:
    """ "Every cycle contains an optional node". Since a DECIDE node's only edge to a
    non-optional node is its one NEXT, such a cycle also breaks B1, so it cannot be a
    fixture that fails exactly one check; B4 must still catch it."""
    data = backbone_data()
    data["nodes"].append({"id": "record_pleura", "type": "RECORD"})
    data["edges"] += [
        {"source": "decide_pleura", "target": "record_pleura", "relation": "OPTION"},
        {"source": "record_pleura", "target": "decide_pleura", "relation": "NEXT"},
    ]

    failed = _validate(data, vocab, templates).failed
    assert any(f.check is C.B4 and "optional" in f.message for f in failed)
