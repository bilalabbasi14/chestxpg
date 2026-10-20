"""Serving the built frontend from the API server (decision 0013, design §5.3): app routes
get index.html (single-page app fallback), built files are served as they are, /api/v1 is
unchanged, nothing outside the build folder is reachable, and the server stays read-only."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from chestxpg.webapi import Settings, create_app
from tests.unit.webapi.conftest import API

INDEX = b"<!doctype html><title>ChestXPG reviewer</title><div id=root></div>\n"
SCRIPT = b"console.log('app');\n"
SECRET = b"outside the build folder\n"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    build = tmp_path / "dist"
    (build / "assets").mkdir(parents=True)
    (build / "index.html").write_bytes(INDEX)
    (build / "assets" / "app.js").write_bytes(SCRIPT)
    (tmp_path / "secret.txt").write_bytes(SECRET)
    return build


def _client(**settings: Any) -> Iterator[Any]:
    from fastapi.testclient import TestClient

    with TestClient(create_app(Settings(code_version="test", **settings))) as client:
        yield client


@pytest.fixture
def client(dist: Path) -> Iterator[Any]:
    yield from _client(frontend_dir=dist)


@pytest.mark.parametrize(
    "path",
    ["/", "/graphs", "/graphs/seed-v0-draft", "/runs/demo-1", f"/runs/demo-1/studies/{'a' * 64}"],
)
def test_app_routes_get_index_html(client: Any, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 200
    assert response.content == INDEX
    assert response.headers["content-type"].startswith("text/html")


def test_built_files_are_served(client: Any) -> None:
    response = client.get("/assets/app.js")

    assert response.status_code == 200
    assert response.content == SCRIPT
    assert "javascript" in response.headers["content-type"]


def test_a_missing_built_file_is_404_not_the_app(client: Any) -> None:
    assert client.get("/assets/missing.js").status_code == 404


def test_api_routes_are_unchanged(client: Any) -> None:
    meta = client.get(API + "/meta")

    assert meta.status_code == 200 and meta.json()["api_version"] == "v1"
    unknown = client.get(API + "/no-such-endpoint")
    assert unknown.status_code == 404
    assert unknown.headers["content-type"].startswith("application/json")
    assert client.get("/api/elsewhere").status_code == 404


@pytest.mark.integrity
@pytest.mark.parametrize(
    "path",
    [
        "/..%2Fsecret.txt",
        "/%2e%2e/secret.txt",
        "/%2e%2e%2fsecret.txt",
        "/assets/..%2F..%2Fsecret.txt",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/..%5Csecret.txt",
        "/C:%5CWindows%5Cwin.ini",
        "/%2Fetc%2Fpasswd",
        "/a%00b",
    ],
)
def test_path_traversal_against_the_static_mount_is_rejected(
    client: Any, dist: Path, path: str
) -> None:
    response = client.get(path)

    assert response.status_code == 404, (path, response.status_code)
    assert SECRET not in response.content
    assert (dist.parent / "secret.txt").read_bytes() == SECRET


@pytest.mark.integrity
def test_write_methods_are_not_allowed(client: Any) -> None:
    for method in ("post", "put", "patch", "delete"):
        assert getattr(client, method)("/").status_code == 405, method
        assert getattr(client, method)("/assets/app.js").status_code == 405, method


def test_the_openapi_schema_does_not_list_the_frontend(client: Any) -> None:
    paths = client.app.openapi()["paths"]

    assert all(p.startswith(API) for p in paths)


def test_without_a_frontend_only_the_api_is_served(dist: Path) -> None:
    for client in _client():
        assert client.get("/").status_code == 404
        assert client.get(API + "/meta").status_code == 200


# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------


class FakeServe:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def __call__(self, app: Any, **kwargs: Any) -> None:
        self.calls.append((app, kwargs))


def _main(argv: list[str], serve: FakeServe) -> int:
    from chestxpg.webapi.__main__ import main

    result: int = main(argv, serve=serve)
    return result


def test_cli_serves_the_frontend_on_localhost(
    dist: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    serve = FakeServe()

    assert _main(["--serve-frontend", str(dist)], serve) == 0
    ((app, kwargs),) = serve.calls
    assert app.state.settings.frontend_dir == dist
    assert kwargs["host"] == "127.0.0.1"
    assert "WARNING" not in capsys.readouterr().err


def test_cli_keeps_the_hosting_warning_with_a_frontend(
    dist: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    serve = FakeServe()

    assert _main(["--serve-frontend", str(dist), "--host", "0.0.0.0"], serve) == 0
    assert "WARNING" in capsys.readouterr().err


@pytest.mark.parametrize("problem", ["missing", "no-index"])
def test_cli_refuses_a_folder_that_is_not_a_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], problem: str
) -> None:
    folder = tmp_path / "dist"
    if problem == "no-index":
        folder.mkdir()
    serve = FakeServe()

    assert _main(["--serve-frontend", str(folder)], serve) == 2
    assert serve.calls == []
    assert "index.html" in capsys.readouterr().err
