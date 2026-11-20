"""Enumerations fixed by the spec, shared across modules.

Enums mirrored from `enums` in the vocabulary file keep its member order; an integrity test
checks that they stay equal. Concept IDs and region names are not enums: they are plain
strings checked against the loaded vocabulary at runtime.
"""

from enum import StrEnum


class Assertion(StrEnum):
    """Entry-level assertion states (spec §4.1, §4.5; vocab `enums.assertion`)."""

    PRESENT_DEFINITE = "present_definite"
    PRESENT_PROBABLE = "present_probable"
    INDETERMINATE = "indeterminate"
    ABSENT = "absent"


class Side(StrEnum):
    """Patient side (spec §4.1; vocab `enums.side`)."""

    RIGHT = "right"
    LEFT = "left"
    BILATERAL = "bilateral"
    MIDLINE = "midline"
    NA = "n/a"


class Zone(StrEnum):
    """Lung zone (spec §4.1; vocab `enums.zone`)."""

    UPPER = "upper"
    MIDDLE = "middle"
    LOWER = "lower"
    DIFFUSE = "diffuse"
    NA = "n/a"


class RegionStatus(StrEnum):
    """Region assessment status (spec §4.1; vocab `enums.region_status`)."""

    PENDING = "pending"
    ASSESSED = "assessed"
    NOT_ASSESSED = "not_assessed"


class ConceptQueryStatus(StrEnum):
    """Per-region concept query status (spec §4.5; vocab `enums.concept_query_status`)."""

    QUERIED = "queried"
    NOT_QUERIED = "not_queried"
    NOT_ASSESSED = "not_assessed"


class ConceptStatus(StrEnum):
    """Concept status (spec §4.5; vocab `enums.concept_status`)."""

    ACTIVE = "active"
    MAPPING_ONLY = "mapping_only"
    EXCLUDED = "excluded"
    DERIVED = "derived"
    CANDIDATE = "candidate"
    OTHER = "other"


class ConceptKind(StrEnum):
    """Concept kind (vocab `enums.concept_kind`)."""

    FINDING = "finding"
    DEVICE = "device"
    DERIVED = "derived"
    OTHER = "other"


class Split(StrEnum):
    """Data splits (spec §8.4; DEV and VAL are drawn from POOL per run, §7.1). SMOKE is not a
    data split: smoke tests of the real models on public images, allowed only in a run
    manifest marked `smoke_test: true`; measures and exports refuse it unless asked
    (decision 0016)."""

    PILOT = "PILOT"
    TEST = "TEST"
    CONFIRM = "CONFIRM"
    POOL = "POOL"
    DEV = "DEV"
    VAL = "VAL"
    SMOKE = "SMOKE"


class Arm(StrEnum):
    """Experimental arms (spec §9.1). The evolution run number of F is a separate field."""

    A = "A"
    B = "B"
    D = "D"
    F = "F"


class Outcome(StrEnum):
    """Node run outcome (spec §4.2)."""

    OK = "ok"
    PARSE_FAIL = "parse_fail"
    REFUSED = "refused"
    BUDGET_EXHAUSTED = "budget_exhausted"
    ERROR = "error"


class FailureCode(StrEnum):
    """Failure log codes (spec §5.2 "Logged as", §5.5 FINAL_CHECK)."""

    PARSE_FAIL = "parse_fail"
    CONCEPT_UNMAPPED = "concept_unmapped"
    REFUSED = "refused"
    INVALID_CHOICE = "invalid_choice"
    GUIDANCE_FAIL = "guidance_fail"
    ADVICE_DISCARDED = "advice_discarded"
    BUDGET_FLOOR = "budget_floor"
    FORCED_TEMPLATE = "forced_template"
    SYSTEM_FAIL = "system_fail"
    # §5.5 FINAL_CHECK (decisions 0001 amendment, 0010; spec v0.7.3 §2.2)
    UNSUPPORTED_NEGATIVE = "unsupported_negative"  # negative sentence removed (R3)
    # the final check's advisory LLM review flagged; no longer produced, as the review was
    # removed (2026-11-19), but kept so older logs still read
    CONTRADICTION_UNRESOLVED = "contradiction_unresolved"
    FINAL_CHECK_FAILED = "final_check_failed"  # the kept report fails a code check
    # QUALITY_CHECK: an affected region without a reason on the list, ignored (decision 0010
    # amendment 2026-11-20)
    QUALITY_FLAG_WITHOUT_REASON = "quality_flag_without_reason"
    # QUALITY_CHECK in advisory mode: a flag with a reason, counted but not applied (decision
    # 0010 amendment 2026-11-20, "Quality flags advisory")
    QUALITY_FLAG_NOT_APPLIED = "quality_flag_not_applied"
    # a region read's finding kept with an invalid or missing side or zone, or a severity,
    # set to n/a (decision 0010 amendment 2026-11-20)
    ATTRIBUTE_COERCED = "attribute_coerced"
