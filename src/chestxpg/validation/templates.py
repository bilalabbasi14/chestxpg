"""Template manifests (spec §3.2, §3.4 B7; decision 0009 amendment, decisions 0012, 0017).

- `graphs/templates.txt`: every template ID the seed graph and evolution may use; B7 checks
  graph nodes against it.
- `graphs/arm_templates.txt`: the templates of arms A and B, which no graph uses (spec §9.1,
  §9.4). B7 never reads it, so no graph node can name an arm's template. An ID followed by
  `provisional` belongs to an arm that is not built yet (arm B).

One ID per line; blank lines and lines starting with `#` are ignored. Only IDs live here;
template text lives in the template-set files (decision 0016).
"""

from dataclasses import dataclass
from pathlib import Path

from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR

DEFAULT_TEMPLATE_MANIFEST = DEFAULT_REGISTRY_DIR / "templates.txt"
DEFAULT_ARM_TEMPLATE_MANIFEST = DEFAULT_REGISTRY_DIR / "arm_templates.txt"
PROVISIONAL = "provisional"


class TemplateManifestError(ValueError):
    pass


def _lines(path: Path) -> list[tuple[int, list[str]]]:
    """(line number, words) of each line that is not blank or a comment."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise TemplateManifestError(f"cannot read template manifest {path}: {e}") from e
    lines = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append((number, line.split()))
    return lines


def load_template_ids(path: Path = DEFAULT_TEMPLATE_MANIFEST) -> frozenset[str]:
    """The manifest's template IDs, for `validate(..., template_ids=...)`. Raises
    `TemplateManifestError` for an unreadable file, a duplicate, an ID containing whitespace
    or a manifest without IDs."""
    ids: set[str] = set()
    for number, words in _lines(path):
        if len(words) > 1:
            raise TemplateManifestError(f"{path}: line {number}: whitespace inside a template ID")
        if words[0] in ids:
            raise TemplateManifestError(
                f"{path}: line {number}: duplicate template ID {words[0]!r}"
            )
        ids.add(words[0])
    if not ids:
        raise TemplateManifestError(f"{path}: no template IDs")
    return frozenset(ids)


@dataclass(frozen=True)
class ArmTemplateIds:
    active: frozenset[str]
    provisional: frozenset[str]  # IDs of an arm not built yet: no template is required

    @property
    def all(self) -> frozenset[str]:
        return self.active | self.provisional


def load_arm_template_ids(path: Path = DEFAULT_ARM_TEMPLATE_MANIFEST) -> ArmTemplateIds:
    """The arm template manifest: an ID per line, optionally followed by `provisional`.
    Raises `TemplateManifestError` as `load_template_ids` does, and for any other marker."""
    active: set[str] = set()
    provisional: set[str] = set()
    for number, words in _lines(path):
        template_id, *marker = words
        if len(marker) > 1:
            raise TemplateManifestError(f"{path}: line {number}: one ID and one marker at most")
        if marker and marker[0] != PROVISIONAL:
            raise TemplateManifestError(f"{path}: line {number}: unknown marker {marker[0]!r}")
        if template_id in active | provisional:
            raise TemplateManifestError(
                f"{path}: line {number}: duplicate template ID {template_id!r}"
            )
        (provisional if marker else active).add(template_id)
    if not active | provisional:
        raise TemplateManifestError(f"{path}: no template IDs")
    return ArmTemplateIds(frozenset(active), frozenset(provisional))
