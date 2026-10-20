"""The web app's committed test fixtures match what the API serves (decision 0013). The
frontend tests read graphs, validation reports, diffs and the viz colour tables from
webapp/src/test-fixtures/; this fails when any of them is stale."""

import importlib.util
from functools import cache
from types import ModuleType

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integrity

SCRIPT = REPO_ROOT / "scripts" / "export_webapp_fixtures.py"


@cache
def exporter() -> ModuleType:
    spec = importlib.util.spec_from_file_location("export_webapp_fixtures", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_webapp_fixtures_equal_a_fresh_export() -> None:
    module = exporter()
    stale = module.stale(module.build())

    assert stale == [], (
        f"stale web app fixtures {stale}; run: uv run python scripts/export_webapp_fixtures.py"
    )


def test_viz_styles_cover_every_node_kind_and_diff_status() -> None:
    import json

    styles = json.loads((exporter().OUT_DIR / "viz_styles.json").read_text(encoding="utf-8"))

    assert set(styles["node_kinds"]) == {"startend", "mandatory", "decide", "optional", "missing"}
    assert (
        set(styles["diff_statuses"])
        == set(styles["diff_links"])
        == {
            "added",
            "removed",
            "changed",
        }
    )
