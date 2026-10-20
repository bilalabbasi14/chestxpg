"""The frontend's committed OpenAPI export matches the API (decision 0013). The web app's
TypeScript types are generated from webapp/src/api/openapi.json; if the backend changes
without a fresh export, this fails instead of the frontend silently drifting."""

import pytest

from chestxpg.webapi.__main__ import openapi_bytes
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integrity

COMMITTED = REPO_ROOT / "webapp" / "src" / "api" / "openapi.json"
REGENERATE = (
    "uv run python -m chestxpg.webapi export-openapi webapp/src/api/openapi.json, "
    "then (in webapp/) npm run gen:api, and commit both files"
)


def test_committed_openapi_export_equals_a_fresh_export() -> None:
    assert COMMITTED.is_file(), f"no committed export; run: {REGENERATE}"
    assert COMMITTED.read_bytes() == openapi_bytes(), (
        f"webapp/src/api/openapi.json is stale; run: {REGENERATE}"
    )
