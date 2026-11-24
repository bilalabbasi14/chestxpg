"""Runner settings and the draft template IDs (decision 0010). Template text is written on
PILOT (spec §3.2, §9.4); only IDs appear here."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from chestxpg.backends.types import DecodingParams


@dataclass(frozen=True)
class ClassifierLabel:
    """One classifier label's concept and fixed threshold (§9.2 "fixed per-label
    thresholds")."""

    # The real table is config/classifier_table.yaml (spec v0.8 §20 #39, thresholds chosen on
    # PILOT 2026-11-24); tests use a fixture table.

    concept: str
    threshold: float


# DRAFT(spec§9.2): PROBE samples at temperature > 0; the value is not given.
PROBE_TEMPERATURE = 0.7

# DRAFT(spec§3.2): template IDs. ASSESS_REGION uses the node's own `prompt_template`; its
# stricter retry appends STRICT_SUFFIX. ZOOM/PROBE IDs follow decision 0003 item 7.
STRICT_SUFFIX = ":strict"
QUALITY_TEMPLATE_ID = "quality_v1"
ZOOM_TEMPLATE_PREFIX = "zoom:"
PROBE_TEMPLATE_PREFIX = "probe:"
SECOND_READ_TEMPLATE_ID = "second_read_v1"
# GENERATE_REPORT, VERIFY_EVIDENCE and FINAL_CHECK have no template: none calls a model
# (spec v0.7.3 W-1; researcher decisions 2026-11-19 and 2026-11-23).

# DRAFT(spec§3.2): output schema IDs not defined by the spec.
QUALITY_SCHEMA_ID = "quality_v1"
TARGETED_SCHEMA_ID = "targeted_answer_v2"

# Decoding is temperature 0 except PROBE (§9.2).
DECODING = DecodingParams(temperature=0)


class QualityFlagUse(StrEnum):
    """What QUALITY_CHECK's region flags do (decision 0010 amendment 2026-11-20, "Quality
    flags advisory").

    - `hedge` (spec v0.7 §3.2, §5.4): the flags are stored, so a flagged region's read gets
      the quality note, the verifier hedges its present_* entries, and no negative is written
      for its concepts.
    - `advisory`: each flag is logged `quality_flag_not_applied` and none is stored, so
      nothing acts on it. The quality fields are stored either way.
    """

    HEDGE = "hedge"
    ADVISORY = "advisory"


@dataclass(frozen=True)
class RunnerConfig:
    """`classifier_table`: label -> concept/threshold; without it SECOND_READ has no runner
    and a graph using it is refused (decision 0007). `quality_flags`: hedge, as the spec has
    it, unless a run chooses advisory (decision 0010 amendment 2026-11-20).
    `other_placeholders`: lower-cased words an OTHER text may not be on its own (none by
    default; a run loads them from config; decision 0010 amendment 2026-11-24)."""

    classifier_table: Mapping[str, ClassifierLabel] | None = None
    probe_temperature: float = PROBE_TEMPERATURE
    quality_flags: QualityFlagUse = QualityFlagUse.HEDGE
    other_placeholders: frozenset[str] = frozenset()
