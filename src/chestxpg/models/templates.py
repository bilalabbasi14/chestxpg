"""Prompt template sets (spec v0.7 §3.2, §9.4, §12.3; decisions 0016, 0017).

Prompt text lives in a template-set file, never in code (hard rule 3). A set has:
- `id` and `status` (`placeholder`, `draft`, `frozen`);
- `templates`: a template ID, or a pattern with `*` wildcards, to a template: a string (the
  user part alone) or a `system` and a `user` part;
- `fragments`: named text, inserted into a template with `{@name}` when the set loads, or
  rendered by the field builders (line formats, the quality note, the stricter-retry block).
  A fragment never inserts another;
- `parameters`: named lists of IDs (the writer's region order);
- `tools`: IDs that name a tool, not a prompt (the second-read classifier).

Finding a template: the exact ID; else the longest matching pattern. A pattern matches a
stricter retry `<base>:strict` only if it ends in `:strict` itself; without one, the retry is
its base's template with the `strict_retry` fragment before the user part.

A backend renders the template the request names, filling `{field}` placeholders with the
fields it builds from that request only (`fields`), so a template cannot reach anything the
request does not carry (§4.2). A run of blank lines an empty field leaves becomes one
paragraph break, and each part is stripped. The template's SHA-256, over both parts and
the set's fragments (which the field builders render into prompts), is logged with the
call (§12.3; decision 0017 amendment 2026-11-10).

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
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from chestxpg.executor.runners import STRICT_SUFFIX
from chestxpg.models.errors import TemplateError

PLACEHOLDER = "placeholder"
WILDCARD = "*"
STRICT_FRAGMENT = "strict_retry"
PARTS = frozenset({"system", "user"})
_FRAGMENT_REF = re.compile(r"\{@([A-Za-z_][A-Za-z0-9_]*)\}")
_BLANK_RUN = re.compile(r"\n{3,}")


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
    parameters: dict[str, list[str]] = Field(default_factory=dict)
    tools: dict[str, str] = Field(default_factory=dict)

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
            sha256=_sha256(base.system, user, self.fragments),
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

    def parameter(self, name: str) -> list[str]:
        if name not in self.parameters:
            raise TemplateError(f"template set {self.id!r} has no parameter {name!r}")
        return list(self.parameters[name])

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


def _sha256(system: str | None, user: str, fragments: Mapping[str, str]) -> str:
    content = {"system": system, "user": user, "fragments": dict(fragments)}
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


def _parameters(data: dict[str, Any]) -> dict[str, list[str]]:
    value = data.get("parameters", {})
    if not isinstance(value, dict):
        raise TemplateError("parameters: not a mapping")
    for name, ids in value.items():
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise TemplateError(f"parameters: {name!r} is not a list of IDs")
    return value


def _template(key: Any, value: Any, fragments: Mapping[str, str]) -> Template:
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
        sha256=_sha256(system, user, fragments),
    )


def load_template_set(path: Path, *, allow_placeholder: bool = False) -> TemplateSet:
    """Read and check a set. Raises `TemplateError` for an unusable file, and for the
    placeholder set unless `allow_placeholder` (smoke tests only)."""
    try:
        raw = path.read_bytes()
        data = yaml.safe_load(raw)
    except OSError:
        raise TemplateError("the template set cannot be read") from None
    except yaml.YAMLError:
        raise TemplateError("the template set is not YAML") from None
    if not isinstance(data, dict):
        raise TemplateError("the template set is not a mapping")
    texts = data.get("templates")
    if not isinstance(texts, dict) or not texts:
        raise TemplateError("templates: none given")
    fragments = _fragments(data)
    tools = _text_map(data, "tools")
    for tool in tools:
        if tool in texts:
            raise TemplateError(f"tools: {tool!r} is also a template")
    templates = {key: _template(key, value, fragments) for key, value in texts.items()}
    try:
        loaded = TemplateSet(
            id=data.get("id", ""),
            status=data.get("status"),
            sha256=hashlib.sha256(raw).hexdigest(),
            templates=templates,
            fragments=fragments,
            parameters=_parameters(data),
            tools=tools,
        )
    except ValidationError as error:
        fields = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})
        raise TemplateError(f"the template set has an invalid {', '.join(fields)}") from None
    if loaded.status == PLACEHOLDER and not allow_placeholder:
        raise TemplateError(
            f"template set {loaded.id!r} is a placeholder for smoke tests, never for experiments"
        )
    return loaded
