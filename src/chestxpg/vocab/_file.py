"""Typed view of the parts of a vocabulary file the loader uses (structure of vocab_v0.1.yaml).

Fields the loader does not use (sources, notes, round-trip test, ...) are ignored.
Fields whose absence is a named vocabulary problem are optional here and checked in
`_checks`, so that they are reported with their own code.
"""

from pydantic import BaseModel, ConfigDict, Field


class _FileModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class FileScopeExtensions(_FileModel):
    """A region's scope extensions (vocabulary v0.2); its review fields are not read."""

    items: list[str] = Field(default_factory=list)


class FileRegion(_FileModel):
    sides_allowed: list[str]
    asks: list[str]
    limitation_sentence: str | None = None
    # the region's text for the prompt templates (decision 0017); optional
    display: str | None = None
    scope: list[str] = Field(default_factory=list)
    scope_extensions: FileScopeExtensions | None = None


class FileApplicable(_FileModel):
    """A concept's `side` or `zone` block."""

    applicable: bool
    values: list[str] = Field(default_factory=list)


class FilePertinentNegative(_FileModel):
    value: bool


class FileOtherConstraints(_FileModel):
    assertions: list[str]
    side_optional: bool
    max_tokens: int = Field(ge=1)


class FileConcept(_FileModel):
    id: str
    status: str
    kind: str
    display: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    blockable_terms: list[str] = Field(default_factory=list)  # optional (V7-9)
    owner_region: str | None = None
    secondary_regions: list[str] = Field(default_factory=list)
    assertions: list[str] | None = None
    side: FileApplicable | None = None
    zone: FileApplicable | None = None
    pertinent_negative: FilePertinentNegative | None = None
    chexpert_label: str | None = None
    constraints: FileOtherConstraints | None = None


class FileHardRule(_FileModel):
    id: str


class FileEvaluatorMapping(_FileModel):
    all_labels: list[str] | None = None
    gate_labels: list[str] | None = None
    inverse_map: dict[str, list[str]] | None = None


class FileAbsentSided(_FileModel):
    """The sided negative phrase (vocabulary v0.2 C3): its placeholders are checked, but the
    vocabulary does not expose it, so the writer cannot use it (R3w; open item V13)."""

    phrase: str


class FileLexicon(_FileModel):
    """The report writer's lexicon (D14). Checked in `_checks` when present."""

    assertion_phrases: dict[str, str]
    zone_phrase: str
    device_present: str | None = None
    other_present: str
    absent_sided: FileAbsentSided | None = None


class FileVocabulary(_FileModel):
    enums: dict[str, list[str]]
    hard_rules: list[FileHardRule]
    regions: dict[str, FileRegion]
    concepts: list[FileConcept]
    evaluator_mappings: dict[str, FileEvaluatorMapping]
    lexicon: FileLexicon | None = None  # required by the writer (`Vocabulary.lexicon`)
    negation_cues: list[str] = Field(default_factory=list)  # optional (V7-9)
