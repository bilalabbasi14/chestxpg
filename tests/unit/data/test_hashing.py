"""Study-ID hashing (spec v0.7 §8.3; decision 0014): HMAC-SHA256 hex of the ID's UTF-8 bytes with
a secret key, in the shape the tracer accepts."""

import hashlib
import hmac
from pathlib import Path

import pytest

from chestxpg.data import errors, hashing
from chestxpg.tracing.writers import STUDY_HASH
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integrity


def test_study_hash_is_deterministic() -> None:
    assert hashing.study_hash("70000001", b"a key") == hashing.study_hash("70000001", b"a key")


def test_different_ids_have_different_hashes() -> None:
    assert hashing.study_hash("70000001", b"a key") != hashing.study_hash("70000002", b"a key")


def test_file_sha256_is_over_the_raw_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.bin"
    path.write_bytes(b"one\r\ntwo\n")

    assert hashing.file_sha256(path) == hashlib.sha256(b"one\r\ntwo\n").hexdigest()


# ---------------------------------------------------------------------------
# the keyed hash and its key
# ---------------------------------------------------------------------------

VARIABLE = "CHESTXPG_HASH_KEY"


def test_study_hash_is_hmac_sha256_with_the_key() -> None:
    expected = hmac.new(b"a key", b"70000001", hashlib.sha256).hexdigest()

    assert hashing.study_hash("70000001", b"a key") == expected


def test_another_key_gives_another_hash() -> None:
    assert hashing.study_hash("70000001", b"one") != hashing.study_hash("70000001", b"two")


def test_a_key_is_required() -> None:
    with pytest.raises(TypeError):
        hashing.study_hash("70000001")


def test_an_empty_key_is_refused() -> None:
    with pytest.raises(ValueError, match="key"):
        hashing.study_hash("70000001", b"")


def test_the_tracer_accepts_the_keyed_hash() -> None:
    assert STUDY_HASH.fullmatch(hashing.study_hash("70000001", b"a key"))


def test_the_test_key_is_fixed_and_says_it_is_not_secret() -> None:
    """The demo's hashes, the web fixtures and the e2e test depend on this exact value."""
    assert hashing.TEST_HASH_KEY == b"chestxpg-test-key-not-secret"


def test_the_key_comes_from_the_environment(tmp_path: Path) -> None:
    assert hashing.load_hash_key({VARIABLE: " a secret\n"}, tmp_path / "none") == b"a secret"


def test_the_environment_wins_over_the_key_file(tmp_path: Path) -> None:
    file = tmp_path / "key"
    file.write_text("from the file\n", encoding="utf-8")

    assert hashing.load_hash_key({VARIABLE: "from the variable"}, file) == b"from the variable"


@pytest.mark.parametrize("environ", [{}, {VARIABLE: ""}, {VARIABLE: "  "}])
def test_the_key_comes_from_the_file_if_the_variable_is_unset_or_blank(
    tmp_path: Path, environ: dict[str, str]
) -> None:
    file = tmp_path / "key"
    file.write_text("from the file\n", encoding="utf-8")

    assert hashing.load_hash_key(environ, file) == b"from the file"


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


def test_the_documented_test_key_is_refused_for_a_real_run(tmp_path: Path) -> None:
    """It is public, so hashes made with it could be reversed by anyone."""
    public = hashing.TEST_HASH_KEY.decode()
    file = tmp_path / "key"
    file.write_text(public, encoding="utf-8")

    with pytest.raises(errors.DataFileError, match="test key"):
        hashing.load_hash_key({VARIABLE: public}, tmp_path / "none")
    with pytest.raises(errors.DataFileError, match="test key"):
        hashing.load_hash_key({}, file)


def test_the_key_file_is_git_ignored() -> None:
    ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert hashing.HASH_KEY_FILE in ignored


KEY_FILE_ENCODING = "the key file is read as plain UTF-8"


@pytest.mark.xfail(strict=True, reason=KEY_FILE_ENCODING)
def test_a_byte_order_mark_is_not_part_of_the_key(tmp_path: Path) -> None:
    """PowerShell's UTF-8 output starts with one, and the same key must give the same hashes
    from the file as from the variable."""
    file = tmp_path / "key"
    file.write_bytes(b"\xef\xbb\xbfa secret\r\n")

    assert hashing.load_hash_key({}, file) == hashing.load_hash_key({VARIABLE: "a secret"}, file)


@pytest.mark.xfail(strict=True, reason=KEY_FILE_ENCODING)
def test_a_key_file_in_another_encoding_is_an_error_without_its_content(tmp_path: Path) -> None:
    """Windows PowerShell's `>` writes UTF-16."""
    file = tmp_path / "key-file"
    file.write_text("a secret\n", encoding="utf-16")

    with pytest.raises(errors.DataFileError) as exc:
        hashing.load_hash_key({}, file)
    assert "key-file" in str(exc.value) and "UTF-8" in str(exc.value)
    assert "secret" not in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__suppress_context__
