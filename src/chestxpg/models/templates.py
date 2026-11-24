"""Prompt template sets (spec v0.7 §3.2, §9.4, §12.3; decisions 0016, 0017).

Prompt text lives in a template-set file, never in code (hard rule 3). A set has:
- `id` and `status` (`placeholder`, `draft`, `frozen`);
- `templates`: a template ID, or a pattern with `*` wildcards, to a template: a string (the
  user part alone) or a `system` and a `user` part;
- `fragments`: named text, inserted into a template with `{@name}` when the set loads, or
  rendered by the field builders (line formats, the quality note, the stricter-retry block).
  A fragment never inserts another;
- `tools`: IDs that name a tool, not a prompt (the second-read classifier);
- `options` (decision 0020): switches for how the field builders render region reads, all off
  by default: `region_description` (the injected schema asks first for a free-text
  "description", logged with the reply and never used) and `region_findings_without_yes_no`
  (a concept the region asks as a yes/no question is not also listed or offered as a finding);
- `extends` (decision 0020): another set's file name, in the same folder, that this set
  varies. Its templates and fragments are the base's, each replaced where this set gives its
  own, and its tools are the base's. One level only: a base never extends another. The set's
  SHA-256 is over both files' bytes, the base's first.

Finding a template: the exact ID; else the longest matching pattern. A pattern matches a
stricter retry `<base>:strict` only if it ends in `:strict` itself; without one, the retry is
its base's template with the `strict_retry` fragment before the user part.

A backend renders the template the request names, filling `{field}` placeholders with the
fields it builds from that request only (`fields`), so a template cannot reach anything the
request does not carry (§4.2). A run of blank lines an empty field leaves becomes one
paragraph break, and each part is stripped. The template's SHA-256, over both parts and
the set's fragments (which the field builders render into prompts), and over the set's
options where one is on, is logged with the call (§12.3; decision 0017 amendment 2026-11-10;
decision 0020).

The region-read variants V0-V4 are named sets (`TEMPLATE_SET_NAMES`, decision 0020): V0 is
the draft set itself, V1-V4 extend it.

`status: placeholder` marks the smoke-test set (config/templates/smoke_placeholder.yaml): it
is refused unless the caller passes `allow_placeholder=True`, which only the smoke-test script
does, so placeholder text can never reach an experiment. Real sets are written on PILOT
(`draft`) and frozen before pre-registration (`frozen`).
"""

import hashlib
import json
import re
import string
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from chestxpg.executor.runners import STRICT_SUFFIX
from chestxpg.models.errors import TemplateError

PLACEHOLDER = "placeholder"
WILDCARD = "*"
STRICT_FRAGMENT = "strict_retry"
# The key that held the writer's region order (decision 0017, T3), refused since spec v0.7.3
# moved that order into code.
RETIRED_PARAMETERS = "parameters"
PARTS = frozenset({"system", "user"})
EXTENDS = "extends"
OPTIONS = "options"
# The region-read prompt variants, by name (decision 0020): V0 is the draft set, V1 begins the
# reply with a description, V2 asks for seen findings only and lists "absent" first, V3 is both,
# V4 is V3 with findings tied to the description and the heart read asked about its width,
# V5 is V3 with a per-concept checklist and reworded guidance and controller (task 3d), and V6
# is V5 with one item shape per concept and an OTHER-only Part 1 (task 3d iteration 2), and V7
# is V6 with OTHER at most once per region (task 3d iteration 3), and V8 is V7 with an
# OTHER-only Part 1 that does not name Part 2 (task 3d round 2, vocabulary v0.3), and V9 is
# V8 with an OTHER-only Part 1 that asks for the decision first and names the empty list.
TEMPLATE_SET_NAMES: dict[str, str] = {
    "V0": "templates_v0.1.yaml",
    "V1": "region_v1.yaml",
    "V2": "region_v2.yaml",
    "V3": "region_v3.yaml",
    "V4": "region_v4.yaml",
    "V5": "region_v5.yaml",
    "V6": "region_v6.yaml",
    "V7": "region_v7.yaml",
    "V8": "region_v8.yaml",
    "V9": "region_v9.yaml",
}
_FRAGMENT_REF = re.compile(r"\{@([A-Za-z_][A-Za-z0-9_]*)\}")
_BLANK_RUN = re.compile(r"\n{3,}")


class TemplateOptions(BaseModel):
    """How the field builders render region reads (decision 0020); every option is off by
    default, and other reads ignore them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    region_description: StrictBool = False
    region_findings_without_yes_no: StrictBool = False
    # each listed finding concept may be answered `not_seen` (researcher decision 2026-11-23)
    region_findings_checklist: StrictBool = False
    # `not_seen` is one more assertion of each listed concept's own findings branch, not a
    # branch of its own, so the schema offers one item shape per concept (task 3d iteration 2);
    # needs the checklist
    region_checklist_one_item: StrictBool = False
    # the findings list takes at most one OTHER item per covered region (task 3d iteration 3)
    region_other_at_most_once: StrictBool = False


class Template(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str  # the ID or pattern that matched (a derived retry: its base's key + `:strict`)
    system: str | None
    user: str
    fields: frozenset[str]
    sha256: str


class RenderedPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system: str | None
    user: str
    template_sha256: str


class TemplateSet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    status: Literal["placeholder", "draft", "frozen"]
    sha256: str  # of the file
    templates: dict[str, Template]
    fragments: dict[str, str] = Field(default_factory=dict)
    tools: dict[str, str] = Field(default_factory=dict)
    options: TemplateOptions = Field(default_factory=TemplateOptions)

    def is_tool(self, template_id: str) -> bool:
        return template_id in self.tools

    def template(self, template_id: str) -> Template:
        """The exact ID's template, else the longest matching pattern's; a stricter retry
        without a pattern of its own is derived from its base."""
        if template_id in self.tools:
            raise TemplateError(
                f"{template_id!r} is a tool ({self.tools[template_id]}), not a prompt"
            )
        if template_id in self.templates:
            return self.templates[template_id]
        strict = template_id.endswith(STRICT_SUFFIX)
        matches = [
            t
            for key, t in self.templates.items()
            if WILDCARD in key
            and key.endswith(STRICT_SUFFIX) == strict
            and _matches(key, template_id)
        ]
        if matches:
            return max(matches, key=lambda t: len(t.key))
        if strict:
            return self._strict(template_id, self.template(template_id[: -len(STRICT_SUFFIX)]))
        raise TemplateError(f"template set {self.id!r} has no template for {template_id!r}")

    def _strict(self, template_id: str, base: Template) -> Template:
        if STRICT_FRAGMENT not in self.fragments:
            raise TemplateError(
                f"template set {self.id!r} has no {STRICT_FRAGMENT!r} fragment for {template_id!r}"
            )
        block = self.fragments[STRICT_FRAGMENT]
        user = f"{block}\n\n{base.user}"
        return Template(
            key=base.key + STRICT_SUFFIX,
            system=base.system,
            user=user,
            fields=base.fields | _fields(STRICT_FRAGMENT, block),
            sha256=_sha256(base.system, user, self.fragments, self.options),
        )

    def fragment(self, name: str, fields: Mapping[str, str] | None = None) -> str:
        """A fragment rendered with `fields`."""
        if name not in self.fragments:
            raise TemplateError(f"template set {self.id!r} has no fragment {name!r}")
        text = self.fragments[name]
        given = fields or {}
        missing = sorted(_fields(name, text) - set(given))
        if missing:
            raise TemplateError(f"fragment {name!r} uses fields {missing} that were not given")
        return text.format_map(given)

    def render(self, template_id: str, fields: Mapping[str, str]) -> RenderedPrompt:
        """Render with `fields`, read only for the placeholders the template uses."""
        template = self.template(template_id)
        unknown = sorted(template.fields - set(fields))
        if unknown:
            raise TemplateError(
                f"template {template.key!r} uses fields {unknown} that the request does not give"
            )
        system = _finish(template.system.format_map(fields)) if template.system else None
        return RenderedPrompt(
            system=system,
            user=_finish(template.user.format_map(fields)),
            template_sha256=template.sha256,
        )


def _finish(text: str) -> str:
    return _BLANK_RUN.sub("\n\n", text).strip()


def _sha256(
    system: str | None, user: str, fragments: Mapping[str, str], options: TemplateOptions
) -> str:
    content: dict[str, Any] = {"system": system, "user": user, "fragments": dict(fragments)}
    switched_on = options.model_dump(exclude_defaults=True)
    if switched_on:  # a set without options hashes as before decision 0020
        content["options"] = switched_on
    parts = json.dumps(content, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()


def _matches(pattern: str, template_id: str) -> bool:
    parts = pattern.split(WILDCARD)
    return re.fullmatch(".*".join(re.escape(part) for part in parts), template_id) is not None


def _fields(key: str, text: str) -> frozenset[str]:
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError:
        raise TemplateError(f"templates: {key!r} has an unclosed or stray brace") from None
    names = {name for _, name, _, _ in parsed if name is not None}
    if "" in names or any(not name.isidentifier() for name in names):
        raise TemplateError(f"templates: {key!r} has a placeholder that is not a field name")
    return frozenset(names)


def _expand(key: str, text: str, fragments: Mapping[str, str]) -> str:
    def insert(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in fragments:
            raise TemplateError(f"templates: {key!r} inserts an unknown fragment {name!r}")
        return fragments[name]

    return _FRAGMENT_REF.sub(insert, text)


def _text_map(data: dict[str, Any], section: str) -> dict[str, str]:
    value = data.get(section, {})
    if not isinstance(value, dict):
        raise TemplateError(f"{section}: not a mapping")
    for name, text in value.items():
        if not isinstance(name, str) or not isinstance(text, str):
            raise TemplateError(f"{section}: {name!r} is not a name with text")
    return value


def _fragments(data: dict[str, Any]) -> dict[str, str]:
    fragments = _text_map(data, "fragments")
    for name, text in fragments.items():
        if _FRAGMENT_REF.search(text):
            raise TemplateError(f"fragments: {name!r} inserts another fragment")
        _fields(name, text)
    return fragments


def _template(
    key: Any, value: Any, fragments: Mapping[str, str], options: TemplateOptions
) -> Template:
    if not isinstance(key, str):
        raise TemplateError(f"templates: {key!r} is not a template ID")
    raw_system: Any = None
    if isinstance(value, str):
        raw_user: Any = value
    elif isinstance(value, dict):
        if set(value) - PARTS:
            raise TemplateError(f"templates: {key!r} has a part other than system and user")
        raw_system, raw_user = value.get("system"), value.get("user")
        if not isinstance(raw_user, str):
            raise TemplateError(f"templates: {key!r} has no user part")
        if raw_system is not None and not isinstance(raw_system, str):
            raise TemplateError(f"templates: {key!r} has a system part that is not text")
    else:
        raise TemplateError(f"templates: {key!r} must be text or a system and user part")
    system = _expand(key, raw_system, fragments) if raw_system is not None else None
    user = _expand(key, raw_user, fragments)
    return Template(
        key=key,
        system=system,
        user=user,
        fields=_fields(key, system or "") | _fields(key, user),
        sha256=_sha256(system, user, fragments, options),
    )


def _options(data: dict[str, Any]) -> TemplateOptions:
    value = data.get(OPTIONS, {})
    if not isinstance(value, dict):
        raise TemplateError(f"{OPTIONS}: not a mapping")
    try:
        options = TemplateOptions.model_validate(value)
    except ValidationError as error:
        names = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})
        raise TemplateError(f"{OPTIONS}: {', '.join(names)} unknown or not true/false") from None
    if options.region_checklist_one_item and not options.region_findings_checklist:
        raise TemplateError(f"{OPTIONS}: region_checklist_one_item needs region_findings_checklist")
    return options


def _read(path: Path) -> tuple[bytes, dict[str, Any]]:
    try:
        raw = path.read_bytes()
        data = yaml.safe_load(raw)
    except OSError:
        raise TemplateError("the template set cannot be read") from None
    except yaml.YAMLError:
        raise TemplateError("the template set is not YAML") from None
    if not isinstance(data, dict):
        raise TemplateError("the template set is not a mapping")
    return raw, data


def _base_of(path: Path, data: dict[str, Any]) -> tuple[bytes, dict[str, Any]] | None:
    """The base set's bytes and content, for a set that extends one."""
    name = data.get(EXTENDS)
    if name is None:
        return None
    if not isinstance(name, str) or Path(name).name != name or name in {"", ".", ".."}:
        raise TemplateError(f"{EXTENDS}: give the base set's file name, in the same folder")
    if name == path.name:
        raise TemplateError(f"{EXTENDS}: a set cannot extend itself")
    raw, base = _read(path.parent / name)
    if EXTENDS in base:
        raise TemplateError(f"{EXTENDS}: the base set {name!r} extends another (one level only)")
    if "tools" in data:
        raise TemplateError("tools: a set that extends another takes its base's tools")
    return raw, base


def _merged(section: str, base: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """A section of a set that extends `base`: the base's entries, each replaced by this
    set's own where it gives one."""
    mine, theirs = data.get(section, {}), base.get(section, {})
    if not isinstance(mine, dict) or not isinstance(theirs, dict):
        raise TemplateError(f"{section}: not a mapping")
    return {**theirs, **mine}


def named_template_set(name: str, folder: Path) -> Path:
    """The file of a named region-read variant (`TEMPLATE_SET_NAMES`) in `folder`."""
    if name not in TEMPLATE_SET_NAMES:
        raise TemplateError(
            f"no template set is named {name!r}; the names are {', '.join(TEMPLATE_SET_NAMES)}"
        )
    return folder / TEMPLATE_SET_NAMES[name]


def load_template_set(path: Path, *, allow_placeholder: bool = False) -> TemplateSet:
    """Read and check a set. Raises `TemplateError` for an unusable file, and for the
    placeholder set unless `allow_placeholder` (smoke tests only)."""
    raw, data = _read(path)
    base = _base_of(path, data)
    for content in (data,) if base is None else (data, base[1]):
        if RETIRED_PARAMETERS in content:
            raise TemplateError(
                f"{RETIRED_PARAMETERS}: a set no longer has them; the report's section order "
                "is set in code (spec v0.7.3 W-1 §2.1)"
            )
    options = _options(data)
    sections = dict(data)
    base_status = None
    if base is not None:
        base_raw, base_data = base
        base_status = base_data.get("status")
        raw = base_raw + raw  # the set's hash is over both files, the base's first
        for section in ("templates", "fragments"):
            sections[section] = _merged(section, base_data, data)
        sections["tools"] = base_data.get("tools", {})
    texts = sections.get("templates")
    if not isinstance(texts, dict) or not texts:
        raise TemplateError("templates: none given")
    fragments = _fragments(sections)
    tools = _text_map(sections, "tools")
    for tool in tools:
        if tool in texts:
            raise TemplateError(f"tools: {tool!r} is also a template")
    templates = {key: _template(key, value, fragments, options) for key, value in texts.items()}
    try:
        loaded = TemplateSet(
            id=data.get("id", ""),
            status=data.get("status"),
            sha256=hashlib.sha256(raw).hexdigest(),
            templates=templates,
            fragments=fragments,
            tools=tools,
            options=options,
        )
    except ValidationError as error:
        fields = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})
        raise TemplateError(f"the template set has an invalid {', '.join(fields)}") from None
    if PLACEHOLDER in (loaded.status, base_status) and not allow_placeholder:
        raise TemplateError(
            f"template set {loaded.id!r} is a placeholder for smoke tests, never for experiments"
        )
    return loaded
