"""The fields a template may use (spec v0.7 §4.2, §5.1; decisions 0016, 0017).

What a role may see is what its request type carries: study content comes from the request
alone. Fixed vocabulary text (display names, region scope, the sides and zones an answer may
take) is looked up by the IDs the request carries. Line formats and optional blocks are
fragments of the template set, so no prompt text is written here. Call IDs, image references,
decoding and the raw quality flags are not content.

A field is built only when a template uses it; a field the request cannot give (a region's
name for a zoom) is a `TemplateError` then. Structured values are JSON; lists keep their
order. The placeholder mapping is recorded in decision 0017.

Entry IDs begin with the hashed study ID, so a prompt never shows one: it shows a short
alias instead (`EntryAliases`, decision 0017 amendment 2026-11-10), and the backend reads
the reply's aliases back to the real IDs.
"""

import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, TypeVar

from chestxpg.backends.types import (
    ControllerContext,
    GuidanceContext,
    TextLLMRequest,
    VLMFreeTextRequest,
    VLMRequest,
)
from chestxpg.enums import Side, Zone
from chestxpg.executor import PROCEED
from chestxpg.models.errors import TemplateError
from chestxpg.models.parsing import controller_schema
from chestxpg.models.templates import TemplateSet
from chestxpg.state.models import OTHER_CONCEPT_ID, SentenceKind
from chestxpg.validation import COVERS_SEPARATOR, INPUT_CROP_SIDES, OUTPUT_SCHEMA_PREFIX
from chestxpg.vocab.vocabulary import Vocabulary

# The fragments the builders render (decision 0017).
QUALITY_NOTE = "quality_note"
CONCEPT_LINE = "concept_line"
YES_NO_QUESTION = "yes_no_question"
REGION_HEADING = "region_heading"
REGION_LINE = "region_line"
HOP_HEADING = "hop_heading"
NO_TRANSITIONS = "no_transitions"
NO_ADVICE = "no_advice"
PROCEED_ACTION = "proceed_action"
NUMBERED_SENTENCE = "numbered_sentence"
# Part 2 of a region read, left out when the read asks no yes/no question
YES_NO_PART = "yes_no_part"
YES_NO_PART_MERGED = "yes_no_part_merged"
# The template parameter that fixes the writer's region order (decision 0017, T3).
REPORT_REGION_ORDER = "report_region_order"

T = TypeVar("T")
ALIAS_PREFIX = "e"
ENTRY_IDS = "entry_ids"  # the reply field that lists entries (writer, verifier)


class Fields(Mapping[str, str]):
    """Field name -> value, each built when first read."""

    def __init__(self, builders: Mapping[str, Callable[[], str]]) -> None:
        self._builders = dict(builders)
        self._values: dict[str, str] = {}

    def __getitem__(self, name: str) -> str:
        if name not in self._values:
            self._values[name] = self._builders[name]()
        return self._values[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._builders)

    def __len__(self) -> int:
        return len(self._builders)


class EntryAliases:
    """Per-prompt aliases for entry IDs: `e1`, `e2`, ... in the order the prompt first
    shows the entries. `restore` reads a reply's aliases back to the real IDs in every
    `entry_ids` list; a value the prompt did not show is left as written, and so matches
    no entry, as an unknown entry ID would not."""

    def __init__(self) -> None:
        self._by_entry: dict[str, str] = {}
        self._by_alias: dict[str, str] = {}

    def alias(self, entry_id: str) -> str:
        if entry_id not in self._by_entry:
            alias = f"{ALIAS_PREFIX}{len(self._by_entry) + 1}"
            self._by_entry[entry_id] = alias
            self._by_alias[alias] = entry_id
        return self._by_entry[entry_id]

    @property
    def mapping(self) -> dict[str, str]:
        """Alias -> entry ID."""
        return dict(self._by_alias)

    def restore(self, value: Any) -> Any:
        """A copy of a parsed reply with its aliases read back."""
        if isinstance(value, dict):
            return {
                key: self._entry_ids(item) if key == ENTRY_IDS else self.restore(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [self.restore(item) for item in value]
        return value

    def _entry_ids(self, value: Any) -> Any:
        if not isinstance(value, list):
            return self.restore(value)
        return [self._by_alias.get(v, v) if isinstance(v, str) else v for v in value]


def _unavailable(name: str, why: str) -> TemplateError:
    return TemplateError(f"field {name!r} is not available for this request: {why}")


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _quoted(values: Iterable[str]) -> str:
    return ", ".join(f'"{v}"' for v in values)


def _in_order(values: Iterable[T], order: Sequence[T]) -> list[T]:
    present = set(values)
    return [v for v in order if v in present]


def _display(vocabulary: Vocabulary, concept: str) -> str:
    return vocabulary.concept(concept).display or concept


# ---------------------------------------------------------------------------
# the VLM: region reads, targeted reads, the quality check
# ---------------------------------------------------------------------------


class _VLMRequestFields:
    def __init__(self, request: VLMRequest, vocabulary: Vocabulary, templates: TemplateSet):
        self.request = request
        self.vocabulary = vocabulary
        self.templates = templates

    def covers(self, name: str) -> list[str]:
        schema_id = self.request.output_schema_id
        if not schema_id.startswith(OUTPUT_SCHEMA_PREFIX):
            raise _unavailable(name, "not a region read")
        return schema_id.removeprefix(OUTPUT_SCHEMA_PREFIX).split(COVERS_SEPARATOR)

    def single_region(self, name: str) -> str:
        covers = self.covers(name)
        if len(covers) != 1:
            raise _unavailable(name, "a read of several regions")
        return covers[0]

    def crop(self) -> Side | None:
        return INPUT_CROP_SIDES.get(self.request.crop) if self.request.crop else None

    def crop_side(self) -> str:
        side = self.crop()
        if side is None:
            raise _unavailable("crop_side", "a full-image read")
        return side.value

    def asked(self, region: str, concepts: list[str]) -> list[str]:
        """The region's concepts that the request asks, in the vocabulary's order."""
        return [c for c in concepts if c in self.request.finding_concepts]

    def findings_of(self, region: str) -> list[str]:
        return self.asked(region, self.vocabulary.question_set(region).finding_concepts)

    def per_region(self, name: str, lines_of: Callable[[str], list[str]]) -> str:
        covers = self.covers(name)
        if len(covers) == 1:
            return "\n".join(lines_of(covers[0]))
        blocks = []
        for region in covers:
            heading = self.templates.fragment(
                REGION_HEADING,
                {"region_id": region, "region_display": self.vocabulary.region_display(region)},
            )
            blocks.append("\n".join([heading, *lines_of(region)]))
        return "\n\n".join(blocks)

    def concept_lines(self, region: str) -> list[str]:
        return [
            self.templates.fragment(
                CONCEPT_LINE,
                {"concept_id": c, "concept_display": _display(self.vocabulary, c)},
            )
            for c in self.findings_of(region)
            if c != OTHER_CONCEPT_ID  # the template explains OTHER apart
        ]

    def question_lines(self, region: str) -> list[str]:
        concepts = self.vocabulary.question_set(region).yes_no_concepts
        return [
            self.templates.fragment(
                YES_NO_QUESTION,
                {"concept_id": c, "concept_display": _display(self.vocabulary, c)},
            )
            for c in concepts
            if c in self.request.yes_no_concepts
        ]

    def yes_no_part(self, fields: Mapping[str, str]) -> str:
        """Part 2, the questions block: left out when no covered region asks a yes/no
        question (decision 0017 amendment 2026-11-10); the schema still requires the
        empty yes/no list."""
        covers = self.covers("yes_no_part")
        if not any(self.question_lines(region) for region in covers):
            return ""
        name = YES_NO_PART if len(covers) == 1 else YES_NO_PART_MERGED
        return self.templates.fragment(name, fields)

    def quality_note(self) -> str:
        covers = self.covers("quality_note")
        flagged = [r for r in covers if r in self.request.quality_flags]
        if not flagged:
            return ""
        displays = ", ".join(self.vocabulary.region_display(r) for r in flagged)
        return self.templates.fragment(QUALITY_NOTE, {"flagged_region_displays": displays})

    def allowed_sides(self) -> str:
        """The region's combined listing: every side its findings branches allow (decision
        0017 item 5); the schema keeps each concept's own."""
        crop = self.crop()
        sides = [
            side
            for region in self.covers("allowed_sides")
            for concept in self.findings_of(region)
            for side in self.vocabulary.allowed_sides(region, concept, crop_side=crop)
        ]
        return _quoted(_in_order(sides, [s.value for s in Side]))

    def allowed_zones(self) -> str:
        zones = [
            zone
            for region in self.covers("allowed_zones")
            for concept in self.findings_of(region)
            if concept != OTHER_CONCEPT_ID
            for zone in self.vocabulary.allowed_zones(concept)
        ]
        return _quoted(_in_order(zones, [z.value for z in Zone]))

    def concept(self, name: str) -> str:
        if self.request.output_schema_id.startswith(OUTPUT_SCHEMA_PREFIX):
            raise _unavailable(name, "a region read asks several concepts")
        if len(self.request.finding_concepts) != 1:
            raise _unavailable(name, "the request does not ask exactly one concept")
        return self.request.finding_concepts[0]

    def concept_sides(self) -> str:
        concept = self.concept("concept_sides")
        sides = [
            side
            for region in self.vocabulary.region_ids()
            if concept in self.vocabulary.question_set(region).finding_concepts
            for side in self.vocabulary.allowed_sides(region, concept)
        ]
        return _quoted(_in_order(sides, [s.value for s in Side]))

    def region_list(self) -> str:
        return "\n".join(
            self.templates.fragment(
                REGION_LINE,
                {"region_id": r, "region_display": self.vocabulary.region_display(r)},
            )
            for r in self.vocabulary.region_ids()
        )

    def fields(self) -> Fields:
        v = self.vocabulary
        fields = Fields(
            {
                "region_id": lambda: self.single_region("region_id"),
                "region_display": lambda: v.region_display(self.single_region("region_display")),
                "region_displays": lambda: ", ".join(
                    v.region_display(r) for r in self.covers("region_displays")
                ),
                "region_scope": lambda: ", ".join(
                    dict.fromkeys(s for r in self.covers("region_scope") for s in v.region_scope(r))
                ),
                "quality_note": self.quality_note,
                "finding_concepts": lambda: self.per_region("finding_concepts", self.concept_lines),
                "yes_no_questions": lambda: self.per_region(
                    "yes_no_questions", self.question_lines
                ),
                "yes_no_part": lambda: self.yes_no_part(fields),
                "allowed_sides": self.allowed_sides,
                "allowed_zones": self.allowed_zones,
                "other_max_tokens": lambda: str(v.other_max_tokens()),
                "crop_side": self.crop_side,
                "concept_id": lambda: self.concept("concept_id"),
                "concept_display": lambda: _display(v, self.concept("concept_display")),
                "concept_sides": self.concept_sides,
                "region_list": self.region_list,
                "output_schema": lambda: _json(self.request.output_schema),
            }
        )
        return fields


def vlm_fields(request: VLMRequest, vocabulary: Vocabulary, templates: TemplateSet) -> Fields:
    return _VLMRequestFields(request, vocabulary, templates).fields()


def free_text_fields(request: VLMFreeTextRequest) -> Fields:
    """Arm A sees the image and the template only."""
    return Fields({})


# ---------------------------------------------------------------------------
# the text LLM: writer, verifier, final check
# ---------------------------------------------------------------------------


def _planned_sentences(
    request: TextLLMRequest, templates: TemplateSet, aliases: EntryAliases
) -> list[dict[str, Any]]:
    """Each planned sentence as plan_report made it, its entries as aliases, with the
    region it is grouped under: a limitation's own; for a finding, the first region in the
    fixed order among those of the entries it cites (decision 0017 item 3 (ii)); none for a
    negative."""
    order = templates.parameter(REPORT_REGION_ORDER)
    rank = {region: n for n, region in enumerate(order)}
    region_of = {e.entry_id: e.region for e in request.evidence}
    items = []
    for sentence in request.planned_sentences:
        region = sentence.region if sentence.kind is SentenceKind.LIMITATION else None
        if sentence.kind is SentenceKind.FINDING:
            regions = [region_of[i] for i in sentence.entry_ids if i in region_of]
            region = min(regions, key=lambda r: rank.get(r, len(order)), default=None)
        item: dict[str, Any] = {} if region is None else {"region": region}
        shown = sentence.model_dump(mode="json", exclude_none=True)
        shown["entry_ids"] = [aliases.alias(i) for i in sentence.entry_ids]
        item["sentence"] = shown
        items.append(item)
    return items


def text_fields(
    request: TextLLMRequest,
    vocabulary: Vocabulary,
    templates: TemplateSet,
    aliases: EntryAliases | None = None,
) -> Fields:
    """`aliases` collects the entry aliases the prompt shows, for reading the reply."""
    shown_as = aliases if aliases is not None else EntryAliases()

    def region_order() -> str:
        return ", ".join(
            templates.fragment(
                REGION_LINE, {"region_id": r, "region_display": vocabulary.region_display(r)}
            )
            for r in templates.parameter(REPORT_REGION_ORDER)
        )

    def evidence_table() -> str:
        lines = []
        for e in request.evidence:
            display = e.other_text if e.concept == OTHER_CONCEPT_ID else None
            row = {
                "entry_id": shown_as.alias(e.entry_id),
                "concept": e.concept,
                "display": display or _display(vocabulary, e.concept),
                "assertion": e.assertion.value,
                "side": e.side.value,
                "region": e.region,
                "support": [{"source": s.source.value, "agrees": s.agrees} for s in e.support],
            }
            lines.append(json.dumps(row, ensure_ascii=False))
        return "\n".join(lines)

    def numbered_sentences() -> str:
        if request.report is None:
            raise _unavailable("numbered_sentences", "the request carries no report")
        return "\n".join(
            templates.fragment(NUMBERED_SENTENCE, {"number": str(n), "text": s.text})
            for n, s in enumerate(request.report.sentences, start=1)
        )

    def output_schema() -> str:
        if request.output_schema is None:
            raise _unavailable("output_schema", "the request carries no schema")
        return _json(request.output_schema)

    return Fields(
        {
            "planned_sentences": lambda: json.dumps(
                _planned_sentences(request, templates, shown_as), ensure_ascii=False
            ),
            "region_order_displays": region_order,
            "evidence_table": evidence_table,
            "numbered_sentences": numbered_sentences,
            "output_schema": output_schema,
        }
    )


# ---------------------------------------------------------------------------
# guidance and controller
# ---------------------------------------------------------------------------


def guidance_fields(context: GuidanceContext, templates: TemplateSet) -> Fields:
    def subgraph_text() -> str:
        if context.subgraph_hops is None:
            raise _unavailable("subgraph_text", "the request carries tool descriptions")
        blocks = []
        for hop, lines in enumerate(context.subgraph_hops, start=1):
            heading = templates.fragment(HOP_HEADING, {"hop": str(hop)})
            blocks.append("\n".join([heading, *(lines or [templates.fragment(NO_TRANSITIONS)])]))
        return "\n\n".join(blocks)

    def tool_descriptions() -> str:
        if context.tool_descriptions is None:
            raise _unavailable("tool_descriptions", "the request carries the subgraph")
        return "\n".join(context.tool_descriptions)

    return Fields(
        {
            "current_node": lambda: context.current_node,
            "subgraph_text": subgraph_text,
            "state_summary": lambda: _json(context.state_summary.model_dump(mode="json")),
            "recent_steps": lambda: _json(
                [s.model_dump(mode="json", exclude={"call_id"}) for s in context.recent_steps]
            ),
            "tool_descriptions": tool_descriptions,
        }
    )


def controller_fields(
    context: ControllerContext, admissible: Sequence[str], templates: TemplateSet
) -> Fields:
    """The action IDs, and proceed's one fixed description (decision 0017 item 7)."""

    def actions() -> str:
        return "\n".join(
            templates.fragment(PROCEED_ACTION) if action == PROCEED else action
            for action in admissible
        )

    return Fields(
        {
            "state_summary": lambda: _json(context.state_summary.model_dump(mode="json")),
            "advice": lambda: context.advice or templates.fragment(NO_ADVICE),
            "admissible_actions": actions,
            "calls_available": lambda: str(context.calls_remaining),
            "output_schema": lambda: _json(controller_schema(list(admissible))),
        }
    )
