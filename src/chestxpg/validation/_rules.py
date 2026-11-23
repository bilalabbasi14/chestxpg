"""Draft rule tables of the graph validator (decision 0009). Every table that fixes a value
the spec leaves open carries a DRAFT marker; nothing else in `validation` hard-codes them.
"""

import re

from chestxpg.enums import ConceptStatus, Side
from chestxpg.graph.models import NodeType

# DRAFT(spec§3.4 B1): relation vocabulary. NEXT = unconditional successor; a DECIDE node has
# exactly one, its `proceed`. TRIGGERS = deterministic check that fires when its condition
# holds, from ASSESS_REGION (§4.3), to an optional node that returns by NEXT to the
# ASSESS_REGION node's NEXT target (a side trip). OPTION = advised optional action out of a
# DECIDE node, condition optional (§4.3), to an optional node (decision 0009 amendment).
NEXT, TRIGGERS, OPTION = "NEXT", "TRIGGERS", "OPTION"
RELATIONS = frozenset({NEXT, TRIGGERS, OPTION})

# DRAFT(spec§3.4 B1): node operations; the spec names only vlm_query (§3.1).
OPERATIONS = frozenset({"vlm_query"})

# DRAFT(spec§3.2): node `input` names and the side crop they select (patient side, §3.2
# "Crop geometry and laterality"). Decision 0003 open item 1 (graph vs evidence naming)
# stays open; zone crops wait for zone templates.
FULL_IMAGE = "full_image"
INPUT_CROP_SIDES: dict[str, Side | None] = {
    FULL_IMAGE: None,
    "crop:right": Side.RIGHT,
    "crop:left": Side.LEFT,
}
CROP_NAMES = frozenset(name for name, side in INPUT_CROP_SIDES.items() if side is not None)

# DRAFT(spec§20#22): variant IDs. The leading code fixes the variant (V1-V3 §5.4; F1
# §5.5); an optional lowercase suffix describes it. VERIFY_EVIDENCE variants are B1;
# FINAL_CHECK variants are I4's whitelist, F1 alone (it keeps traceability, contradiction
# and negative provenance, §5.5). F3 is removed: it behaved exactly like F1 (spec v0.7
# V7-5). F2 and F4 are removed too: with the report rendered in code, a regeneration
# reproduces it, so they behaved exactly like F1 (spec v0.7.3 §2.2, §2.4).
VERIFY_VARIANT = re.compile(r"(V[1-3])(?:_[a-z0-9_]+)?")
FINAL_CHECK_VARIANT = re.compile(r"(F1)(?:_[a-z0-9_]+)?")
VARIANT_CODES = frozenset({"V1", "V2", "V3", "F1"})

# Probe repetitions allowed by the edit grammar (§7.3 E6: k in {3, 5}).
PROBE_K = frozenset({3, 5})

# §3.2: nodes evolution may add on edges (E1); B3 and B4 refer to them.
OPTIONAL_TYPES = frozenset({NodeType.ZOOM, NodeType.SECOND_READ, NodeType.PROBE})
# B3: optional nodes only on edges leaving these.
OPTIONAL_PREDECESSOR_TYPES = frozenset({NodeType.ASSESS_REGION, NodeType.DECIDE})
# DRAFT(spec§3.4 B4): "cycles only through optional nodes" read as: every node on a cycle is
# optional, DECIDE or RECORD (any number of each, so DECIDE -> ZOOM -> RECORD -> DECIDE is
# allowed), and every cycle contains at least one optional node (DECIDE -> RECORD -> DECIDE
# is not).
CYCLE_ANCHOR_TYPES = frozenset({NodeType.DECIDE, NodeType.RECORD})
MAX_REVISITS_PER_NODE = 1

# Spec v0.7 §3.2, §3.4 B1 (V7-3): an ASSESS_REGION node makes one call plus one stricter
# retry; the retry count is part of the shared procedure, not of the graph.
ASSESS_MAX_CALLS = 2

# DRAFT(spec§3.2): B7 output-schema ID convention, from the §3.1 example
# ("region_findings_v2:pleura"); merged covers are joined with "+".
OUTPUT_SCHEMA_PREFIX = "region_findings_v2:"
COVERS_SEPARATOR = "+"
# Spec v0.7 §3.4 B7 (V7-3): an ASSESS_REGION node's template names its own covers and input,
# assess_region:<covers joined by +>[:crop_<side>] (the §3.2 template library).
ASSESS_TEMPLATE_PREFIX = "assess_region:"
CROP_TEMPLATE_SUFFIX = ":crop_"

# DRAFT(spec§3.4 B5): worst-case model calls per node visit, from the §3.2 table. These are
# upper bounds for B5, not the realised calls used for budget matching (§9.3).
# ASSESS_REGION: the node's own `max_calls` (1 + 1 parse retry in §3.1); PROBE: k.
# GENERATE_REPORT: 0, the report is rendered in code; FINAL_CHECK F1: 0, its code checks
# alone: its advisory review was removed (researcher decision 2026-11-19; it was 1 under spec
# v0.7.3 §2.3). An unknown variant counts as the most expensive (I4 rejects it).
FIXED_CALLS: dict[NodeType, int] = {
    NodeType.START: 0,
    NodeType.END: 0,
    NodeType.RECORD: 0,
    NodeType.QUALITY_CHECK: 1,
    NodeType.DECIDE: 2,  # guidance LLM + controller (§3.2); 0 without an OPTION edge (0009)
    NodeType.ZOOM: 1,
    NodeType.SECOND_READ: 1,
    NodeType.VERIFY_EVIDENCE: 0,  # code rules only (researcher decision 2026-11-23)
    NodeType.GENERATE_REPORT: 0,
}
FINAL_CHECK_CALLS: dict[str, int] = {"F1": 0}

# DRAFT(spec§3.1): the invariant-guaranteed steps the reserve protects: the nodes I1-I4
# require on every path (§3.2 "Protected by"). QUALITY_CHECK and optional nodes are not.
GUARANTEED_TYPES = frozenset(
    {
        NodeType.ASSESS_REGION,
        NodeType.VERIFY_EVIDENCE,
        NodeType.GENERATE_REPORT,
        NodeType.FINAL_CHECK,
    }
)
# Exhaustive worst-case search stops (and fails B5) after this many explored walk prefixes.
MAX_WALKS = 100_000

# --- B8 draft edge-text linter (spec §7.4; the full linter is M7) ---------------------
# Applied to edge `guidance` and `pitfalls` (conditions are B6). Matching is on lowercase
# text after identifier tokens (all caps, or containing "_": OLD_SCAR, ZOOM, V1) are removed,
# so B8 never fires on what B9 reads as an ID.

# DRAFT(spec§7.4): numeric priors (cf. PG §C8): a number not part of an identifier, a
# percentage, or a spelled-out frequency ("one in five", "per cent").
NUMBER_WORDS = "one|two|three|four|five|six|seven|eight|nine|ten|hundred"
NUMERIC_PRIOR_PATTERNS = (
    re.compile(r"(?<![a-z0-9])\d+(?:[.,]\d+)?\s*%?"),
    re.compile(rf"\b(?:{NUMBER_WORDS})\s+(?:in|out of)\s+(?:{NUMBER_WORDS}|\d+)\b"),
    re.compile(r"\bper\s*cent\b|\bpercent\b"),
)

# DRAFT(spec§7.4): study-ID patterns: an ID keyword followed by a number, long digit runs,
# and hex-like hashes of 8+ characters mixing digits and letters.
STUDY_ID_PATTERNS = (
    re.compile(
        r"\b(?:study|patient|case|subject|accession|mrn|exam)\s*(?:id|no\.?|number)?\s*[#:]?\s*\d+"
    ),
    re.compile(r"\b\d{6,}\b"),
    re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b"),
)

# DRAFT(spec§7.4): presence and prevalence wording (assertions about how often findings
# occur, which edge text must never carry).
PREVALENCE_PHRASES = (
    "usually", "often", "commonly", "common", "frequently", "rarely", "typically",
    "most patients", "most studies", "majority of", "prevalence", "prevalent", "incidence",
    "is present", "are present", "is seen in", "is found in", "likely to have", "tends to",
)  # fmt: skip

# DRAFT(spec§7.4): co-occurrence rules (fit assessment R9): two different active concepts
# in one sentence joined by one of these words.
COOCCURRENCE_CONNECTORS = (
    "with", "associated", "implies", "implying", "suggests", "suggesting", "accompanies",
    "accompanied", "along with", "alongside", "together", "when", "expect", "predicts",
    "correlates",
)  # fmt: skip

# Spec v0.7 §4.5 (V7-9): excluded and derived concepts are never written, so their
# vocabulary `blockable_terms` are blocked in edge text (B8, the only control on edge text,
# v0.7.2 V72-3) as in OTHER text.
BLOCKABLE_STATUSES = frozenset({ConceptStatus.EXCLUDED, ConceptStatus.DERIVED})

# DRAFT(spec§7.4): DEV overlap. Any shared run of this many tokens with a DEV report text
# (only when `dev_texts` is given; the repo holds no data).
DEV_OVERLAP_TOKENS = 8
