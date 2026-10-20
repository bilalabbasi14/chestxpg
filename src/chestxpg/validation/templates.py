"""Template manifest: the committed list of template IDs that B7 checks against (spec §3.2,
§3.4 B7; decision 0009 amendment on template naming, decision 0012).

One ID per line; blank lines and lines starting with `#` are ignored. Only IDs live here;
template text is written on PILOT (§3.2, §9.4).
"""

from pathlib import Path

from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR

DEFAULT_TEMPLATE_MANIFEST = DEFAULT_REGISTRY_DIR / "templates.txt"


class TemplateManifestError(ValueError):
    pass


def load_template_ids(path: Path = DEFAULT_TEMPLATE_MANIFEST) -> frozenset[str]:
    """The manifest's template IDs, for `validate(..., template_ids=...)`. Raises
    `TemplateManifestError` for an unreadable file, a duplicate, an ID containing whitespace
    or a manifest without IDs."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise TemplateManifestError(f"cannot read template manifest {path}: {e}") from e
    ids: set[str] = set()
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if any(ch.isspace() for ch in line):
            raise TemplateManifestError(f"{path}: line {number}: whitespace inside a template ID")
        if line in ids:
            raise TemplateManifestError(f"{path}: line {number}: duplicate template ID {line!r}")
        ids.add(line)
    if not ids:
        raise TemplateManifestError(f"{path}: no template IDs")
    return frozenset(ids)
