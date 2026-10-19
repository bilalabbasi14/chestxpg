"""The spec vocabulary loads, validates and generates (integrity)."""

import pytest
import yaml
from jsonschema import Draft202012Validator

from chestxpg.vocab import Vocabulary, load_vocabulary
from tests.conftest import SPEC_DIR, SPEC_VOCAB_PATH

pytestmark = pytest.mark.integrity


@pytest.fixture(scope="module")
def spec_vocab() -> Vocabulary:
    return load_vocabulary(SPEC_VOCAB_PATH)


def _region_ids() -> list[str]:
    # read at collection time without the loader under test
    with SPEC_VOCAB_PATH.open(encoding="utf-8") as f:
        return list(yaml.safe_load(f)["regions"])


def test_spec_vocab_loads_and_validates(spec_vocab: Vocabulary) -> None:
    assert spec_vocab.region_ids()
    assert spec_vocab.active_concept_ids()


@pytest.mark.parametrize("region", _region_ids())
def test_every_region_yields_question_set_and_schema(spec_vocab: Vocabulary, region: str) -> None:
    question_set = spec_vocab.question_set(region)
    schema = spec_vocab.region_output_schema([region])

    assert question_set.region == region
    assert question_set.finding_concepts
    Draft202012Validator.check_schema(schema)


def test_hash_matches_spec_checksums(spec_vocab: Vocabulary) -> None:
    expected = {}
    for line in (SPEC_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            expected[name.strip()] = digest

    assert spec_vocab.sha256 == expected[SPEC_VOCAB_PATH.name]
