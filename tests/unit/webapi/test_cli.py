"""Command line: serve with settings from arguments (localhost by default, a warning naming
the hosting rules otherwise) and a deterministic OpenAPI export (decision 0013)."""

import json
from pathlib import Path
from typing import Any

import pytest


class FakeServe:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def __call__(self, app: Any, **kwargs: Any) -> None:
        self.calls.append((app, kwargs))


def _main(argv: list[str], serve: FakeServe | None = None) -> int:
    from chestxpg.webapi.__main__ import main

    result: int = main(argv, serve=serve or FakeServe())
    return result


def test_openapi_export_is_deterministic(tmp_path: Path) -> None:
    first, second = tmp_path / "a.json", tmp_path / "b.json"

    assert _main(["export-openapi", str(first)]) == 0
    assert _main(["export-openapi", str(second)]) == 0
    assert first.read_bytes() == second.read_bytes()
    assert b"\r" not in first.read_bytes()
    schema = json.loads(first.read_text(encoding="utf-8"))
    assert {
        "/api/v1/meta",
        "/api/v1/graphs",
        "/api/v1/graphs/{graph_id}",
        "/api/v1/graphs/{graph_id}/validation",
        "/api/v1/graphs/diff",
        "/api/v1/runs",
        "/api/v1/runs/{run}",
        "/api/v1/runs/{run}/studies",
        "/api/v1/runs/{run}/studies/{study_hash}",
        "/api/v1/runs/{run}/studies/{study_hash}/steps",
    } == set(schema["paths"])
    assert all(set(ops) == {"get"} for ops in schema["paths"].values())


def test_openapi_export_needs_no_data_files(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)  # no graphs/, runs/ or vocabulary here

    assert _main(["export-openapi", "openapi.json"]) == 0
    assert (tmp_path / "openapi.json").is_file()


def test_serve_uses_the_arguments_and_binds_to_localhost_by_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    serve = FakeServe()
    argv = ["--runs", str(tmp_path / "runs"), "--graphs", str(tmp_path / "g"), "--port", "8123"]

    assert _main(argv, serve) == 0
    ((app, kwargs),) = serve.calls
    assert kwargs["host"] == "127.0.0.1" and kwargs["port"] == 8123
    settings = app.state.settings
    assert settings.runs_dir == tmp_path / "runs" and settings.graphs_dir == tmp_path / "g"
    assert "WARNING" not in capsys.readouterr().err


def test_serve_takes_the_live_step_delay() -> None:
    serve = FakeServe()

    assert _main(["--live-step-delay", "2.5"], serve) == 0
    ((app, _),) = serve.calls
    assert app.state.settings.live_step_delay_s == 2.5


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "::"])
def test_non_localhost_host_prints_the_hosting_rules(
    host: str, capsys: pytest.CaptureFixture[str]
) -> None:
    serve = FakeServe()

    assert _main(["--host", host], serve) == 0
    err = capsys.readouterr().err
    assert "WARNING" in err and host in err
    assert "backend_kind: scripted" in err
    assert "MIMIC-CXR" in err
    assert "decision 0013" in err
    assert serve.calls[0][1]["host"] == host


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_localhost_spellings_print_no_warning(
    host: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _main(["--host", host]) == 0
    assert "WARNING" not in capsys.readouterr().err


def test_cors_origin_is_configurable(tmp_path: Path) -> None:
    serve = FakeServe()

    _main(["--cors-origin", "http://127.0.0.1:4173", "--cors-origin", "http://x:1"], serve)
    assert serve.calls[0][0].state.settings.cors_origins == (
        "http://127.0.0.1:4173",
        "http://x:1",
    )
