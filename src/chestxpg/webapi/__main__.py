"""Command line (decision 0013):

    python -m chestxpg.webapi [--runs DIR] [--graphs DIR] [--vocab FILE] [--templates FILE]
                              [--classifier-table FILE] [--host HOST] [--port PORT]
                              [--cors-origin URL ...]
                              [--code-version ID] [--serve-frontend DIST]
    python -m chestxpg.webapi export-openapi FILE

The first form serves the read-only API with uvicorn, on 127.0.0.1 unless `--host` says
otherwise; any other host prints the hosting rules. With `--serve-frontend webapp/dist` the
same server also serves the built reviewer app (production mode). The second writes the
OpenAPI schema as canonical JSON (sorted keys, LF), from which the frontend generates its
TypeScript types; it needs no data files.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from chestxpg.webapi.app import create_app
from chestxpg.webapi.frontend import INDEX_FILE, is_build
from chestxpg.webapi.settings import DEFAULT_CORS_ORIGINS, Settings

Serve = Callable[..., Any]

HOSTING_RULES = (
    "WARNING: serving on {host}, which other machines can reach. There is no "
    "authentication. Hosting rules (decision 0013, data governance; spec §13): serve only "
    "runs with backend_kind: scripted, or IU X-Ray runs once the IU licence is confirmed; "
    "never serve MIMIC-CXR images, reports or derived logs from a publicly reachable "
    "deployment; logs with report text follow their dataset's rules."
)


def git_code_version() -> str:
    """`git describe --always --dirty` in the working directory, or "unknown"."""
    try:
        result = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def openapi_bytes() -> bytes:
    """The API's OpenAPI schema as canonical JSON (deterministic for a given code version)."""
    schema = create_app(Settings()).openapi()
    return (json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _serve_parser() -> argparse.ArgumentParser:
    defaults = Settings()
    parser = argparse.ArgumentParser(
        prog="python -m chestxpg.webapi",
        description="Serve the read-only reviewer API (or: export-openapi FILE).",
    )
    parser.add_argument("--runs", type=Path, default=defaults.runs_dir, help="runs directory")
    parser.add_argument(
        "--graphs", type=Path, default=defaults.graphs_dir, help="graph registry directory"
    )
    parser.add_argument(
        "--vocab", type=Path, default=defaults.vocabulary_path, help="vocabulary YAML"
    )
    parser.add_argument(
        "--templates",
        type=Path,
        default=defaults.template_manifest_path,
        help="template manifest",
    )
    parser.add_argument(
        "--classifier-table",
        type=Path,
        default=defaults.classifier_table_path,
        help="classifier label table (SECOND_READ targets are checked against it)",
    )
    parser.add_argument("--host", default=defaults.host, help="bind address (default localhost)")
    parser.add_argument("--port", type=int, default=defaults.port)
    parser.add_argument(
        "--cors-origin",
        action="append",
        default=None,
        help=f"allowed frontend origin, repeatable (default {DEFAULT_CORS_ORIGINS[0]})",
    )
    parser.add_argument(
        "--code-version",
        default=None,
        help="code version shown in /meta (default: git describe --always --dirty)",
    )
    parser.add_argument(
        "--serve-frontend",
        type=Path,
        default=None,
        metavar="DIST",
        help="also serve the built reviewer app from DIST (npm run build: webapp/dist)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        default=False,
        help="enable live inference endpoints (requires GPU backend with MedGemma-4B)",
    )
    parser.add_argument(
        "--live-step-delay",
        type=float,
        default=defaults.live_step_delay_s,
        metavar="SECONDS",
        help="pause after each step of a scripted live run "
        f"(default {defaults.live_step_delay_s:g})",
    )
    parser.add_argument(
        "--model-config",
        type=Path,
        default=None,
        metavar="YAML",
        help="model backends config YAML for real VLM inference (requires --live)",
    )
    parser.add_argument(
        "--template-set",
        type=Path,
        default=None,
        metavar="YAML",
        help="template set YAML for real VLM inference (requires --model-config)",
    )
    parser.add_argument(
        "--images-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="directory of chest X-ray images for real VLM inference (requires --model-config)",
    )
    return parser


def _export_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m chestxpg.webapi export-openapi",
        description="Write the OpenAPI schema as canonical JSON.",
    )
    parser.add_argument("file", type=Path)
    return parser


def main(argv: Sequence[str] | None = None, *, serve: Serve | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list[:1] == ["export-openapi"]:
        args = _export_parser().parse_args(args_list[1:])
        args.file.write_bytes(openapi_bytes())
        return 0
    args = _serve_parser().parse_args(args_list)
    if args.serve_frontend is not None and not is_build(args.serve_frontend):
        print(
            f"error: {args.serve_frontend} has no {INDEX_FILE}; build the app first "
            "(cd webapp && npm run build)",
            file=sys.stderr,
        )
        return 2
    if args.model_config is not None and not args.live:
        print("error: --model-config requires --live", file=sys.stderr)
        return 2
    settings = Settings(
        runs_dir=args.runs,
        graphs_dir=args.graphs,
        vocabulary_path=args.vocab,
        template_manifest_path=args.templates,
        classifier_table_path=args.classifier_table,
        host=args.host,
        port=args.port,
        cors_origins=tuple(args.cors_origin) if args.cors_origin else DEFAULT_CORS_ORIGINS,
        code_version=args.code_version if args.code_version is not None else git_code_version(),
        frontend_dir=args.serve_frontend,
        live_mode=args.live,
        live_step_delay_s=args.live_step_delay,
        model_config_path=args.model_config,
        template_set_path=args.template_set,
        images_dir=args.images_dir,
    )
    if not settings.is_localhost:
        print(HOSTING_RULES.format(host=settings.host), file=sys.stderr)
    if serve is None:
        import uvicorn

        serve = uvicorn.run
    serve(create_app(settings), host=settings.host, port=settings.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
