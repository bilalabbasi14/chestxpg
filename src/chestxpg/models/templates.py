"""Prompt template sets (spec v0.7 §3.2, §9.4, §12.3; decision 0016).

Prompt text lives in a template-set file, never in code (hard rule 3). A set has an `id`, a
`status` and `templates`: template ID, or an ID pattern ending in `*`, to text with `{field}`
placeholders. A backend renders the template the request names, with fields built from that
request only (`fields`), so a template cannot reach anything the request does not carry
(§4.2). The rendered template's SHA-256 is logged with the call (§12.3).

`status: placeholder` marks the smoke-test set (config/templates/smoke_placeholder.yaml): it
is refused unless the caller passes `allow_placeholder=True`, which only the smoke-test script
does, so placeholder text can never reach an experiment. Real sets are written on PILOT
(`draft`) and frozen before pre-registration (`frozen`).
"""

import hashlib
import string
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from chestxpg.models.errors import TemplateError

PLACEHOLDER = "placeholder"
WILDCARD = "*"


class Template(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str  # the ID or pattern that matched
    text: str
    fields: frozenset[str]
    sha256: str


class RenderedPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    template_sha256: str


class TemplateSet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    status: Literal["placeholder", "draft", "frozen"]
    sha256: str  # of the file
    templates: dict[str, Template]

    def template(self, template_id: str) -> Template:
        """The exact ID's template, else the one of the longest matching pattern."""
        if template_id in self.templates:
            return self.templates[template_id]
        matches = [t for key, t in self.templates.items() if _matches(key, template_id)]
        if not matches:
            raise TemplateError(f"template set {self.id!r} has no template for {template_id!r}")
        return max(matches, key=lambda t: len(t.key))

    def render(self, template_id: str, fields: Mapping[str, str]) -> RenderedPrompt:
        template = self.template(template_id)
        unknown = sorted(template.fields - set(fields))
        if unknown:
            raise TemplateError(
                f"template {template.key!r} uses fields {unknown} that the request does not give"
            )
        return RenderedPrompt(
            text=template.text.format_map(dict(fields)), template_sha256=template.sha256
        )


def _matches(pattern: str, template_id: str) -> bool:
    if WILDCARD not in pattern:
        return False
    head, _, tail = pattern.partition(WILDCARD)
    return (
        template_id.startswith(head)
        and template_id.endswith(tail)
        and len(template_id) >= len(head) + len(tail)
    )


def _fields(key: str, text: str) -> frozenset[str]:
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError:
        raise TemplateError(f"templates: {key!r} has an unclosed or stray brace") from None
    names = {name for _, name, _, _ in parsed if name is not None}
    if "" in names or any(not name.isidentifier() for name in names):
        raise TemplateError(f"templates: {key!r} has a placeholder that is not a field name")
    return frozenset(names)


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
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in texts.items()):
        raise TemplateError("templates: every key and text must be a string")
    templates = {
        key: Template(
            key=key,
            text=text,
            fields=_fields(key, text),
            sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )
        for key, text in texts.items()
    }
    try:
        loaded = TemplateSet(
            id=data.get("id", ""),
            status=data.get("status"),
            sha256=hashlib.sha256(raw).hexdigest(),
            templates=templates,
        )
    except ValidationError as error:
        fields = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})
        raise TemplateError(f"the template set has an invalid {', '.join(fields)}") from None
    if loaded.status == PLACEHOLDER and not allow_placeholder:
        raise TemplateError(
            f"template set {loaded.id!r} is a placeholder for smoke tests, never for experiments"
        )
    return loaded
