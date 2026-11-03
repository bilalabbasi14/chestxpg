"""Study-ID hashing (spec v0.7 §8.3; decision 0014): the repository's convention, a SHA-256 hex
digest of the ID's UTF-8 bytes, which the tracer accepts."""

import hashlib
import hmac
from pathlib import Path

import pytest

from chestxpg.data import errors, hashing
from chestxpg.tracing.writers import STUDY_HASH
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integrity


def test_study_hash_is_the_sha256_hex_digest_of_the_id() -> None:
    assert hashing.study_hash("70000001") == hashlib.sha256(b"70000001").hexdigest()


def test_study_hash_is_deterministic() -> None:
    assert hashing.study_hash("70000001") == hashing.study_hash("70000001")


def test_different_ids_have_different_hashes() -> None:
    assert hashing.study_hash("70000001") != hashing.study_hash("70000002")


def test_the_tracer_accepts_the_hash() -> None:
    assert STUDY_HASH.fullmatch(hashing.study_hash("70000001"))


def test_file_sha256_is_over_the_raw_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.bin"
    path.write_bytes(b"one\r\ntwo\n")

    assert hashing.file_sha256(path) == hashlib.sha256(b"one\r\ntwo\n").hexdigest()


# ---------------------------------------------------------------------------
# the keyed hash and its key
# ---------------------------------------------------------------------------

KEYED = "the study hash is not keyed yet"
VARIABLE = "CHESTXPG_HASH_KEY"


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_study_hash_is_hmac_sha256_with_the_key() -> None:
    expected = hmac.new(b"a key", b"70000001", hashlib.sha256).hexdigest()

    assert hashing.study_hash("70000001", b"a key") == expected


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_another_key_gives_another_hash() -> None:
    assert hashing.study_hash("70000001", b"one") != hashing.study_hash("70000001", b"two")


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_a_key_is_required() -> None:
    with pytest.raises(TypeError):
        hashing.study_hash("70000001")


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_an_empty_key_is_refused() -> None:
    with pytest.raises(ValueError, match="key"):
        hashing.study_hash("70000001", b"")


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_the_tracer_accepts_the_keyed_hash() -> None:
    assert STUDY_HASH.fullmatch(hashing.study_hash("70000001", b"a key"))


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_the_test_key_is_fixed_and_says_it_is_not_secret() -> None:
    """The demo's hashes, the web fixtures and the e2e test depend on this exact value."""
    assert hashing.TEST_HASH_KEY == b"chestxpg-test-key-not-secret"


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_the_key_comes_from_the_environment(tmp_path: Path) -> None:
    assert hashing.load_hash_key({VARIABLE: " a secret\n"}, tmp_path / "none") == b"a secret"


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_the_environment_wins_over_the_key_file(tmp_path: Path) -> None:
    file = tmp_path / "key"
    file.write_text("from the file\n", encoding="utf-8")

    assert hashing.load_hash_key({VARIABLE: "from the variable"}, file) == b"from the variable"


@pytest.mark.xfail(strict=True, reason=KEYED)
@pytest.mark.parametrize("environ", [{}, {VARIABLE: ""}, {VARIABLE: "  "}])
def test_the_key_comes_from_the_file_if_the_variable_is_unset_or_blank(
    tmp_path: Path, environ: dict[str, str]
) -> None:
    file = tmp_path / "key"
    file.write_text("from the file\n", encoding="utf-8")

    assert hashing.load_hash_key(environ, file) == b"from the file"


@pytest.mark.xfail(strict=True, reason=KEYED)
@pytest.mark.parametrize("file_text", [None, "", " \n"])
def test_a_missing_key_is_an_error_naming_both_places(
    tmp_path: Path, file_text: str | None
) -> None:
    file = tmp_path / "key-file"
    if file_text is not None:
        file.write_text(file_text, encoding="utf-8")

    with pytest.raises(errors.DataFileError) as exc:
        hashing.load_hash_key({}, file)
    assert VARIABLE in str(exc.value) and "key-file" in str(exc.value)


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_the_documented_test_key_is_refused_for_a_real_run(tmp_path: Path) -> None:
    """It is public, so hashes made with it could be reversed by anyone."""
    public = hashing.TEST_HASH_KEY.decode()
    file = tmp_path / "key"
    file.write_text(public, encoding="utf-8")

    with pytest.raises(errors.DataFileError, match="test key"):
        hashing.load_hash_key({VARIABLE: public}, tmp_path / "none")
    with pytest.raises(errors.DataFileError, match="test key"):
        hashing.load_hash_key({}, file)


@pytest.mark.xfail(strict=True, reason=KEYED)
def test_the_key_file_is_git_ignored() -> None:
    ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert hashing.HASH_KEY_FILE in ignored
