"""The fields a template may use (spec v0.7 §4.2, §5.1; decisions 0016, 0017).

What a role may see is what its request type carries: study content comes from the request
alone. Fixed vocabulary text (display names, region scope, the sides and zones each concept
may take) is looked up by the IDs the request carries. Line formats and optional blocks are
fragments of the template set, so no prompt text is written here. Call IDs, image references,
decoding and the raw quality flags are not content.

A field is built only when a template uses it; a field the request cannot give (a region's
name for a zoom) is a `TemplateError` then. Structured values are JSON; lists keep their
order. The placeholder mapping is recorded in decision 0017.

A template set's options change what a region read lists and the schema it injects
(decision 0020): `region_findings_without_yes_no` leaves out of the findings, listed and
offered, each concept its region asks as a yes/no question; `region_description` puts a
required free-text "description" first in the schema; `region_findings_checklist` (researcher
decision 2026-11-23) adds, per covered region, one findings branch that answers one of its
listed concepts (OTHER excepted) `not_seen`, without side or zone; with
`region_checklist_one_item` (task 3d iteration 2), `not_seen` is instead one more assertion of
each listed concept's own branch, side and zone needed only for a concept seen, so the schema
offers one item shape per concept; `region_other_at_most_once` (task 3d iteration 3) lets the
findings list hold at most one OTHER item per covered region. A template may render Part 1
as the field `findings_part`: the `findings_part` fragment, or `findings_part_other_only`
where no covered region lists a concept other than OTHER (the pleura, with its yes/no
concepts left out). The request itself is
unchanged; the parsers never read the description, and drop `not_seen` items without a
failure.

Entry IDs begin with the hashed study ID, so a prompt never shows one: it shows a short
alias instead (`EntryAliases`, decision 0017 amendment 2026-11-10), and the backend reads
the reply's aliases back to the real IDs.
"""

import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, TypeVar

from chestxpg.backends.types import (
    AgentControllerContext,
    AgentGuidanceContext,
    AgentRevisionRequest,
    AgentZoomRequest,
    ControllerContext,
    GuidanceContext,
    TextLLMRequest,
    ToolResult,
    VLMFreeTextRequest,
    VLMRequest,
)
from chestxpg.enums import Side
from chestxpg.executor import PROCEED
from chestxpg.executor.runners import NOT_SEEN
from chestxpg.models.errors import TemplateError
from chestxpg.models.parsing import agent_controller_schema, controller_schema
from chestxpg.models.templates import TemplateSet
from chestxpg.state.models import OTHER_CONCEPT_ID
from chestxpg.validation import COVERS_SEPARATOR, INPUT_CROP_SIDES, OUTPUT_SCHEMA_PREFIX
from chestxpg.vocab.vocabulary import Vocabulary

# The fragments arm B's check results are rendered with (decision 0021; config/templates/arm_b_v1)
NO_RESULTS = "arm_b_no_results"
ZOOM_RESULT = "arm_b_zoom_result"
ZOOM_NO_ANSWER = "arm_b_zoom_no_answer"
SECOND_READ_RESULT = "arm_b_second_read_result"
READING = "arm_b_reading"
ABOVE, BELOW = "arm_b_above", "arm_b_below"
ZOOM_TOOL = "zoom"
# one fragment per tool for arm B's guidance (round 2): the zoom fragment covers both sides
TOOL_FRAGMENTS = {
    "zoom_left": "arm_b_tool_zoom",
    "zoom_right": "arm_b_tool_zoom",
    "second_read": "arm_b_tool_second_read",
    "finish": "arm_b_tool_finish",
}

# The fragments the builders render (decision 0017).
QUALITY_NOTE = "quality_note"
CONCEPT_LINE = "concept_line"
OTHER_LINE = "other_line"
YES_NO_QUESTION = "yes_no_question"
REGION_HEADING = "region_heading"
REGION_LINE = "region_line"
HOP_HEADING = "hop_heading"
NO_TRANSITIONS = "no_transitions"
NO_ADVICE = "no_advice"
PROCEED_ACTION = "proceed_action"
# Part 2 of a region read, left out when the read asks no yes/no question
YES_NO_PART = "yes_no_part"
YES_NO_PART_MERGED = "yes_no_part_merged"
# Part 1 of a region read; the OTHER-only form where no covered region lists another concept
FINDINGS_PART = "findings_part"
FINDINGS_PART_MERGED = "findings_part_merged"
FINDINGS_PART_OTHER_ONLY = "findings_part_other_only"
FINDINGS_PART_OTHER_ONLY_MERGED = "findings_part_other_only_merged"

T = TypeVar("T")
ALIAS_PREFIX = "e"
DESCRIPTION = "description"  # the free-text field a described region read begins with
DESCRIPTION_SCHEMA = {"type": "string", "minLength": 1}
ENTRY_IDS = "entry_ids"  # the reply field that lists entries (the verifier's flags)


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

    def finding(self) -> str:
        if not isinstance(self.request, AgentZoomRequest):
            raise _unavailable("finding", "not an arm-B zoom")
        return self.request.finding_text

    def asked(self, region: str, concepts: list[str]) -> list[str]:
        """The region's concepts that the request asks, in the vocabulary's order."""
        return [c for c in concepts if c in self.request.finding_concepts]

    def questions_of(self, region: str) -> list[str]:
        """The region's yes/no concepts that the request asks."""
        concepts = self.vocabulary.question_set(region).yes_no_concepts
        return [c for c in concepts if c in self.request.yes_no_concepts]

    def findings_of(self, region: str) -> list[str]:
        asked = self.asked(region, self.vocabulary.question_set(region).finding_concepts)
        if not self.templates.options.region_findings_without_yes_no:
            return asked
        questions = set(self.questions_of(region))
        return [c for c in asked if c not in questions]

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
        """The region's asked concepts, each with its own sides and zones, then OTHER's
        sides (OTHER has no zone, and the template explains it apart): exactly what the
        injected schema accepts for each. A combined listing per region offered values some
        concepts do not take (decision 0017 amendment 2026-11-13)."""
        v = self.vocabulary
        crop = self.crop()
        asked = self.findings_of(region)
        lines = [
            self.templates.fragment(
                CONCEPT_LINE,
                {
                    "concept_id": c,
                    "concept_display": _display(v, c),
                    "sides": _quoted(v.allowed_sides(region, c, crop_side=crop)),
                    "zones": _quoted(v.allowed_zones(c)),
                },
            )
            for c in asked
            if c != OTHER_CONCEPT_ID
        ]
        if OTHER_CONCEPT_ID in asked:
            sides = v.allowed_sides(region, OTHER_CONCEPT_ID, crop_side=crop)
            lines.append(self.templates.fragment(OTHER_LINE, {"sides": _quoted(sides)}))
        return lines

    def question_lines(self, region: str) -> list[str]:
        return [
            self.templates.fragment(
                YES_NO_QUESTION,
                {"concept_id": c, "concept_display": _display(self.vocabulary, c)},
            )
            for c in self.questions_of(region)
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

    def findings_part(self, fields: Mapping[str, str]) -> str:
        """Part 1, the findings block: the OTHER-only form when no covered region lists a
        concept other than OTHER, so a checklist never asks for an item it has no line for."""
        covers = self.covers("findings_part")
        listed = any(c != OTHER_CONCEPT_ID for r in covers for c in self.findings_of(r))
        if len(covers) == 1:
            name = FINDINGS_PART if listed else FINDINGS_PART_OTHER_ONLY
        else:
            name = FINDINGS_PART_MERGED if listed else FINDINGS_PART_OTHER_ONLY_MERGED
        return self.templates.fragment(name, fields)

    def quality_note(self) -> str:
        covers = self.covers("quality_note")
        flagged = [r for r in covers if r in self.request.quality_flags]
        if not flagged:
            return ""
        displays = ", ".join(self.vocabulary.region_display(r) for r in flagged)
        return self.templates.fragment(QUALITY_NOTE, {"flagged_region_displays": displays})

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

    def output_schema(self) -> str:
        """The request's schema; for a region read, as the set's options change it."""
        schema = self.request.output_schema
        options = self.templates.options
        if not self.request.output_schema_id.startswith(OUTPUT_SCHEMA_PREFIX):
            return _json(schema)
        if options.region_findings_without_yes_no:
            schema = self.without_questions_in_findings(schema)
        if options.region_checklist_one_item:
            schema = self.with_not_seen_in_branches(schema)
        elif options.region_findings_checklist:
            schema = self.with_not_seen(schema)
        if options.region_other_at_most_once:
            schema = self.with_other_at_most_once(schema)
        if options.region_description:
            schema = _described(schema)
        return _json(schema)

    def with_other_at_most_once(self, schema: dict[str, Any]) -> dict[str, Any]:
        """The findings list holds at most one OTHER item per covered region."""
        once = [
            {
                "contains": {
                    "properties": {
                        "region": {"const": region},
                        "concept": {"const": OTHER_CONCEPT_ID},
                    },
                    "required": ["region", "concept"],
                },
                "minContains": 0,
                "maxContains": 1,
            }
            for region in self.covers("output_schema")
        ]
        findings = {**schema["properties"]["findings"], "allOf": once}
        return {**schema, "properties": {**schema["properties"], "findings": findings}}

    def with_not_seen(self, schema: dict[str, Any]) -> dict[str, Any]:
        """One findings branch per covered region whose list has a concept other than OTHER:
        that concept answered `not_seen`, without side or zone."""
        extra = []
        for region in self.covers("output_schema"):
            listed = [c for c in self.findings_of(region) if c != OTHER_CONCEPT_ID]
            if not listed:
                continue
            extra.append(
                {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["region", "concept", "assertion"],
                    "properties": {
                        "region": {"const": region},
                        "concept": {"enum": listed},
                        "assertion": {"const": NOT_SEEN},
                    },
                }
            )
        if not extra:
            return schema
        findings = schema["properties"]["findings"]
        branches = findings.get("items", {}).get("anyOf", [])
        items = {**findings.get("items", {}), "anyOf": [*branches, *extra]}
        changed = {"type": "array", "items": items}
        return {**schema, "properties": {**schema["properties"], "findings": changed}}

    def with_not_seen_in_branches(self, schema: dict[str, Any]) -> dict[str, Any]:
        """Each listed concept's own findings branch (OTHER excepted) also takes `not_seen`,
        and needs side and zone only for another assertion: one item shape per concept."""
        covers = self.covers("output_schema")
        listed = {(r, c) for r in covers for c in self.findings_of(r) if c != OTHER_CONCEPT_ID}
        findings = schema["properties"]["findings"]
        branches = findings.get("items", {}).get("anyOf")
        if branches is None:
            return schema
        changed = []
        for branch in branches:
            p = branch["properties"]
            if (p["region"]["const"], p["concept"].get("const")) not in listed:
                changed.append(branch)
                continue
            assertions = [*p["assertion"]["enum"], NOT_SEEN]
            seen_only = [k for k in branch["required"] if k in ("side", "zone")]
            changed.append(
                {
                    **branch,
                    "properties": {**p, "assertion": {"enum": assertions}},
                    "required": [k for k in branch["required"] if k not in seen_only],
                    "if": {"properties": {"assertion": {"const": NOT_SEEN}}},
                    "then": {},
                    "else": {"required": seen_only},
                }
            )
        items = {**findings["items"], "anyOf": changed}
        return {
            **schema,
            "properties": {**schema["properties"], "findings": {**findings, "items": items}},
        }

    def without_questions_in_findings(self, schema: dict[str, Any]) -> dict[str, Any]:
        """The schema without the findings branches of a concept its region asks as a yes/no
        question."""
        covers = self.covers("output_schema")
        dropped = {(r, c) for r in covers for c in self.questions_of(r)}
        findings = schema["properties"]["findings"]
        branches = findings.get("items", {}).get("anyOf")
        if branches is None:
            return schema
        kept = [
            b
            for b in branches
            if (b["properties"]["region"]["const"], b["properties"]["concept"]["const"])
            not in dropped
        ]
        items = {**findings["items"], "anyOf": kept}
        changed = {**findings, "items": items} if kept else {"type": "array", "maxItems": 0}
        return {**schema, "properties": {**schema["properties"], "findings": changed}}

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
                "findings_part": lambda: self.findings_part(fields),
                "other_max_tokens": lambda: str(v.other_max_tokens()),
                "crop_side": self.crop_side,
                "finding": self.finding,
                "concept_id": lambda: self.concept("concept_id"),
                "concept_display": lambda: _display(v, self.concept("concept_display")),
                "concept_sides": self.concept_sides,
                "region_list": self.region_list,
                "output_schema": self.output_schema,
            }
        )
        return fields


def _described(schema: dict[str, Any]) -> dict[str, Any]:
    """The schema with a required free-text description first. Schemas are printed with
    sorted keys, and "description" sorts before "findings" and "yes_no"."""
    properties = {DESCRIPTION: DESCRIPTION_SCHEMA, **schema["properties"]}
    required = [DESCRIPTION, *(r for r in schema.get("required", []) if r != DESCRIPTION)]
    return {**schema, "properties": properties, "required": required}


def vlm_fields(request: VLMRequest, vocabulary: Vocabulary, templates: TemplateSet) -> Fields:
    return _VLMRequestFields(request, vocabulary, templates).fields()


def free_text_fields(request: VLMFreeTextRequest, templates: TemplateSet | None = None) -> Fields:
    """Arm A, and arm B's draft, see the image and the template only; arm B's revision also
    sees its draft and its check results."""
    if not isinstance(request, AgentRevisionRequest):
        return Fields({})
    revision = request
    return Fields(
        {
            "draft": lambda: revision.draft_text,
            "tool_results": lambda: tool_results_text(revision.tool_results, _given(templates)),
        }
    )


def _given(templates: TemplateSet | None) -> TemplateSet:
    if templates is None:
        raise _unavailable("tool_results", "no template set to render it with")
    return templates


def tool_results_text(results: Sequence[ToolResult], templates: TemplateSet) -> str:
    """Arm B's check results, one block per tool run, in the set's own words."""
    if not results:
        return templates.fragment(NO_RESULTS)
    lines = []
    for result in results:
        if result.tool == ZOOM_TOOL:
            fields = {
                "side": result.side.value if result.side else "",
                "finding": result.finding or "",
            }
            if result.assertion is None:
                lines.append(templates.fragment(ZOOM_NO_ANSWER, fields))
            else:
                answer = {**fields, "answer": result.assertion.value}
                lines.append(templates.fragment(ZOOM_RESULT, answer))
            continue
        lines.append(templates.fragment(SECOND_READ_RESULT))
        for reading in result.readings:
            above = reading.probability >= reading.threshold
            lines.append(
                templates.fragment(
                    READING,
                    {
                        "label": reading.label,
                        "probability": f"{reading.probability:.2f}",
                        "position": templates.fragment(ABOVE if above else BELOW),
                        "threshold": f"{reading.threshold:.2f}",
                    },
                )
            )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# the text LLM: the verifier's review (no writer: spec v0.7.3 W-1; the final check makes no
# model call: researcher decision 2026-11-19)
# ---------------------------------------------------------------------------


def text_fields(
    request: TextLLMRequest,
    vocabulary: Vocabulary,
    templates: TemplateSet,
    aliases: EntryAliases | None = None,
) -> Fields:
    """`aliases` collects the entry aliases the prompt shows, for reading the reply."""
    shown_as = aliases if aliases is not None else EntryAliases()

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

    def output_schema() -> str:
        if request.output_schema is None:
            raise _unavailable("output_schema", "the request carries no schema")
        return _json(request.output_schema)

    return Fields(
        {
            "evidence_table": evidence_table,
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
        if agent is not None:
            names = dict.fromkeys(TOOL_FRAGMENTS[a] for a in agent.available if a in TOOL_FRAGMENTS)
            return "\n".join(templates.fragment(name) for name in names)
        if context.tool_descriptions is None:
            raise _unavailable("tool_descriptions", "the request carries the subgraph")
        return "\n".join(context.tool_descriptions)

    agent = context if isinstance(context, AgentGuidanceContext) else None

    def draft() -> str:
        if agent is None:
            raise _unavailable("draft", "not arm B")
        return agent.draft_text

    def results() -> str:
        if agent is None:
            raise _unavailable("tool_results", "not arm B")
        return tool_results_text(agent.tool_results, templates)

    return Fields(
        {
            "draft": draft,
            "tool_results": results,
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

    agent = context if isinstance(context, AgentControllerContext) else None

    def draft() -> str:
        if agent is None:
            raise _unavailable("draft", "not arm B")
        return agent.draft_text

    def results() -> str:
        if agent is None:
            raise _unavailable("tool_results", "not arm B")
        return tool_results_text(agent.tool_results, templates)

    def schema() -> str:
        if agent is not None:
            return _json(agent_controller_schema(list(admissible)))
        return _json(controller_schema(list(admissible)))

    return Fields(
        {
            "draft": draft,
            "tool_results": results,
            "state_summary": lambda: _json(context.state_summary.model_dump(mode="json")),
            "advice": lambda: context.advice or templates.fragment(NO_ADVICE),
            "admissible_actions": actions,
            "calls_available": lambda: str(context.calls_remaining),
            "output_schema": schema,
        }
    )
