"""Vocabulary interface (spec §4.5, §3.2 question sets, §12.3 vocabulary tooling)."""

import copy
import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from chestxpg.enums import Assertion, ConceptKind, ConceptStatus, Side
from chestxpg.vocab import _checks, _generate
from chestxpg.vocab._file import FileConcept, FileLexicon
from chestxpg.vocab._yaml import DuplicateKeyError, load_unique
from chestxpg.vocab.errors import VocabularyError, VocabularyProblem


class _VocabModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Concept(_VocabModel):
    id: str
    status: ConceptStatus
    kind: ConceptKind
    display: str | None = None
    # Parser inputs and linter vocabulary (spec §7.4: finding terms must be active concept
    # display names or synonyms); in file order, empty if the file lists none.
    synonyms: list[str] = Field(default_factory=list)
    # Terms OTHER text must not contain when the concept is excluded or derived (spec v0.7
    # §4.5 "OTHER mechanism", V7-9); optional, empty if the file lists none (v0.1).
    blockable_terms: list[str] = Field(default_factory=list)
    owner_region: str | None = None
    secondary_regions: list[str] = Field(default_factory=list)
    pertinent_negative: bool = False
    chexpert_label: str | None = None


class QuestionSet(_VocabModel):
    """A region's generated question set (decision D12)."""

    region: str
    finding_concepts: list[str]  # structured findings list: the region's `asks` + OTHER
    yes_no_concepts: list[str]  # explicit yes/no: `asks` with pertinent_negative true


class MergedQuestionSet(_VocabModel):
    """Union of the question sets of the regions a merged node covers (spec §3.2)."""

    regions: list[str]
    finding_concepts: list[str]  # union of the regions' findings lists, no duplicates
    yes_no_concepts: list[str]  # union of the regions' yes/no concepts, no duplicates


class Lexicon(_VocabModel):
    """The report writer's fixed phrases (spec §4.5 "Lexicon", D14). Placeholders:
    {side_adj}, {display}, {zone_phr}, {zone}, {other_text}, {subtype_display}."""

    assertion_phrases: dict[Assertion, str]
    zone_phrase: str
    device_present: str | None = None
    other_present: str


class Vocabulary:
    """A loaded, validated vocabulary. Build it with `load_vocabulary`.

    The constructor validates `data` and raises `VocabularyError` listing every problem.
    """

    def __init__(self, data: Mapping[str, Any], source_bytes: bytes | None = None) -> None:
        self._data = data
        self._source_bytes = source_bytes  # file bytes the hash is computed over
        self._file = _checks.parse(data)
        self._concepts = {c.id: _to_concept(c) for c in self._file.concepts}
        self._lexicon: Lexicon | None = None  # set by `with_lexicon`

    @property
    def version(self) -> str | None:
        """`metadata.version` as written in the file (e.g. "0.1.0-draft"); None when the file
        does not state it. Free text, not validated (decision 0013 amendment)."""
        metadata = self._data.get("metadata")
        version = metadata.get("version") if isinstance(metadata, Mapping) else None
        return None if version is None else str(version)

    @property
    def sha256(self) -> str:
        """SHA-256 (hex) of the raw vocabulary file bytes (spec §12.4; decision 0003).

        Raises `VocabularyError` if the vocabulary was built from a mapping without bytes.
        """
        if self._source_bytes is None:
            raise VocabularyError(
                [
                    VocabularyProblem(
                        "hash_unavailable",
                        "no source bytes: the hash is over the file, use load_vocabulary",
                    )
                ]
            )
        return hashlib.sha256(self._source_bytes).hexdigest()

    def region_ids(self) -> list[str]:
        """Region IDs in file order."""
        return list(self._file.regions)

    def concept(self, concept_id: str) -> Concept:
        """Any concept, whatever its status, as a copy. Raises `KeyError` for an unknown ID."""
        return self._concepts[concept_id].model_copy(deep=True)

    def concept_ids(self) -> list[str]:
        """Every concept ID, whatever its status, in file order."""
        return [c.id for c in self._file.concepts]

    def active_concept_ids(self) -> list[str]:
        """Active concept IDs in file order."""
        return [c.id for c in self._file.concepts if c.status == ConceptStatus.ACTIVE]

    def question_set(self, region: str) -> QuestionSet:
        """A region's question set (D12). Raises `KeyError` for an unknown region."""
        if region not in self._file.regions:
            raise KeyError(region)
        return QuestionSet(
            region=region,
            finding_concepts=_generate.finding_concepts(self._file, region),
            yes_no_concepts=_generate.yes_no_concepts(self._file, region),
        )

    def merged_question_set(self, covers: Sequence[str]) -> MergedQuestionSet:
        """Union of the covered regions' question sets, without duplicates (spec §3.2)."""
        findings, yes_no = _generate.merged_concepts(self._file, covers)
        return MergedQuestionSet(
            regions=list(covers), finding_concepts=findings, yes_no_concepts=yes_no
        )

    def region_output_schema(
        self, covers: Sequence[str], *, crop_side: Side | None = None
    ) -> dict[str, Any]:
        """JSON schema for an ASSESS_REGION node's output over the union of `covers`.

        With `crop_side`, the side-crop variant: `side` is restricted to the crop's side.
        Raises `KeyError` for an unknown region and `ValueError` for empty or repeated
        `covers`, a crop side a covered region does not allow, or a concept left without
        a side by the crop.
        """
        return _generate.region_output_schema(self._file, covers, crop_side)

    def allowed_sides(
        self, region: str, concept: str, *, crop_side: Side | None = None
    ) -> list[str]:
        """Side values an answer about `concept` in `region` may carry: exactly the output
        schema's `side` enum (`n/a` where the vocabulary lists it, v0.2 C1); for OTHER, whose
        side is optional, the region's sides plus `n/a`.

        Raises `KeyError` for an unknown region and `ValueError` for a concept the region
        does not ask, or a crop side the region does not allow.
        """
        return _generate.allowed_sides(self._file, region, concept, crop_side)

    def allowed_zones(self, concept_id: str) -> list[str]:
        """Zone values an answer about `concept_id` may carry: exactly the findings schema's
        `zone` enum. Raises `KeyError` for an unknown concept and `ValueError` for one with
        no zone (OTHER)."""
        concept = next((c for c in self._file.concepts if c.id == concept_id), None)
        if concept is None:
            raise KeyError(concept_id)
        if concept.zone is None:
            raise ValueError(f"concept {concept_id} has no zone")
        return _generate.zone_enum(concept)

    def region_display(self, region: str) -> str:
        """The region's display name, or its ID if the file gives none (decision 0017).
        Raises `KeyError` for an unknown region."""
        return self._file.regions[region].display or region

    def region_scope(self, region: str) -> list[str]:
        """What the region covers: its `scope` list, then its `scope_extensions` items,
        each once (spec v0.7 §3.2 writes both into the region template; decision 0017).
        Raises `KeyError` for an unknown region."""
        file_region = self._file.regions[region]
        extensions = file_region.scope_extensions.items if file_region.scope_extensions else []
        return list(dict.fromkeys([*file_region.scope, *extensions]))

    def lexicon(self) -> Lexicon:
        """The writer lexicon. Raises `VocabularyError` (`lexicon_missing`) if the file has
        none; when present it was validated on load."""
        if self._lexicon is not None:
            return self._lexicon.model_copy(deep=True)
        lexicon = self._file.lexicon
        if lexicon is None:
            raise VocabularyError(
                [VocabularyProblem("lexicon_missing", "the vocabulary file has no lexicon")]
            )
        return _to_lexicon(lexicon)

    def with_lexicon(self, lexicon: Lexicon) -> "Vocabulary":
        """The same vocabulary writing with `lexicon` instead of its own (the lexicon-swap
        analysis, spec §11.6 item 10; V7-11). Everything else, the hash too, is unchanged:
        record the lexicon's own hash where it is used."""
        swapped = copy.copy(self)
        swapped._lexicon = lexicon.model_copy(deep=True)
        return swapped

    def limitation_sentence(self, region: str) -> str:
        """The region's fixed limitation sentence (D4). Raises `KeyError` for an unknown
        region; validation guarantees every region has one."""
        sentence = self._file.regions[region].limitation_sentence
        assert sentence is not None  # validated
        return sentence

    def negation_cues(self) -> list[str]:
        """Words that OTHER text must not start with (spec v0.7 §4.5 "OTHER mechanism",
        V7-9), in file order, as a copy; empty if the file lists none (v0.1)."""
        return list(self._file.negation_cues)

    def other_max_tokens(self) -> int:
        """Token limit of OTHER's free text (constraints.max_tokens; a runtime check)."""
        (other,) = [c for c in self._file.concepts if c.status == ConceptStatus.OTHER]
        assert other.constraints is not None  # validated
        return other.constraints.max_tokens

    def inverse_map(self, evaluator: str) -> dict[str, list[str]]:
        """Evaluator label -> concept IDs (spec §7.2), as listed in the file.

        Returns a copy. Raises `KeyError` for an unknown evaluator or one without an
        inverse map.
        """
        inverse = self._file.evaluator_mappings[evaluator].inverse_map
        if inverse is None:
            raise KeyError(f"evaluator {evaluator!r} has no inverse_map")
        return {label: list(concept_ids) for label, concept_ids in inverse.items()}

    def evaluator_mapping(self, evaluator: str) -> dict[str, Any]:
        """The file's `evaluator_mappings.<evaluator>` block as written, as a deep copy.

        The loader checks only the label evaluator's `all_labels`, `gate_labels` and
        `inverse_map`; the evaluation module reads and checks the rest (assertion rules,
        label families, strata, GREEN categories; decision 0004 amendment 2026-11-07).
        Raises `KeyError` for an evaluator the file does not list.
        """
        mappings = self._data["evaluator_mappings"]  # a mapping: checked on load
        return copy.deepcopy(dict(mappings[evaluator]))


def _to_concept(c: FileConcept) -> Concept:
    return Concept(
        id=c.id,
        status=ConceptStatus(c.status),
        kind=ConceptKind(c.kind),
        display=c.display,
        synonyms=list(c.synonyms),
        blockable_terms=list(c.blockable_terms),
        owner_region=c.owner_region,
        secondary_regions=list(c.secondary_regions),
        pertinent_negative=c.pertinent_negative.value if c.pertinent_negative else False,
        chexpert_label=c.chexpert_label,
    )


def _to_lexicon(lexicon: FileLexicon) -> Lexicon:
    return Lexicon(
        assertion_phrases={Assertion(k): v for k, v in lexicon.assertion_phrases.items()},
        zone_phrase=lexicon.zone_phrase,
        device_present=lexicon.device_present,
        other_present=lexicon.other_present,
    )


def load_lexicon(path: Path) -> Lexicon:
    """A lexicon file of its own: the single key `lexicon`, in the vocabulary file's lexicon
    form, with the same checks (spec §4.5, D14; the second lexicon, V7-11). Raises
    `VocabularyError` (`yaml_invalid`, `lexicon_invalid`)."""
    try:
        data = load_unique(path.read_bytes())
    except DuplicateKeyError as e:
        raise VocabularyError([VocabularyProblem("duplicate_key", str(e))]) from None
    except yaml.YAMLError as e:
        raise VocabularyError([VocabularyProblem("yaml_invalid", str(e))]) from None
    if not isinstance(data, Mapping) or set(data) != {"lexicon"}:
        raise VocabularyError(
            [VocabularyProblem("lexicon_invalid", "a lexicon file holds the single key 'lexicon'")]
        )
    try:
        lexicon = FileLexicon.model_validate(data["lexicon"])
    except ValidationError as e:
        raise VocabularyError(
            [VocabularyProblem("lexicon_invalid", f"lexicon: {e.error_count()} field errors")]
        ) from None
    problems = list(_checks.lexicon_problems(lexicon))
    if problems:
        raise VocabularyError(problems)
    return _to_lexicon(lexicon)


def load_vocabulary(path: Path) -> Vocabulary:
    """Load and validate a vocabulary file; the hash is over its raw bytes (decision 0003)."""
    source = path.read_bytes()
    try:
        data = load_unique(source)
    except DuplicateKeyError as e:
        raise VocabularyError([VocabularyProblem("duplicate_key", str(e))]) from None
    except yaml.YAMLError as e:
        raise VocabularyError([VocabularyProblem("yaml_invalid", str(e))]) from None
    if not isinstance(data, Mapping):
        raise VocabularyError([VocabularyProblem("yaml_invalid", "top level is not a mapping")])
    return Vocabulary(data, source_bytes=source)
