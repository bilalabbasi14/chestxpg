"""Command line (spec §14 M3: graph visualisation + example traces):

    python -m chestxpg.viz <graph.json> --out <file.md> [--trace <run_dir> --study <hash>]
    python -m chestxpg.viz diff <old.json> <new.json> --out <file.md>

The first form is what the CI render job runs. Without `--out` the Markdown goes to stdout.
Exit status 0 on success, 2 for a graph or run that cannot be read, an unknown study, or
`--trace` without `--study`.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from chestxpg.graph.errors import GraphError
from chestxpg.graph.io import load_graph
from chestxpg.tracing.errors import RunLogError
from chestxpg.tracing.reader import load_run
from chestxpg.viz.diff import render_diff
from chestxpg.viz.render import render


class _UsageError(Exception):
    pass


def _render_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m chestxpg.viz",
        description="Render a graph as Markdown with a Mermaid diagram "
        "(or: python -m chestxpg.viz diff OLD NEW).",
    )
    parser.add_argument("graph", type=Path, help="graph JSON file")
    parser.add_argument("--out", type=Path, default=None, help="Markdown file to write")
    parser.add_argument("--trace", type=Path, default=None, help="run directory (JsonlTracer)")
    parser.add_argument("--study", default=None, help="hashed study ID to overlay (with --trace)")
    return parser


def _diff_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m chestxpg.viz diff", description="Structural diff of two graphs."
    )
    parser.add_argument("old", type=Path, help="old graph JSON file")
    parser.add_argument("new", type=Path, help="new graph JSON file")
    parser.add_argument("--out", type=Path, default=None, help="Markdown file to write")
    return parser


def _render(args: argparse.Namespace) -> str:
    graph = load_graph(args.graph)
    if args.trace is None:
        if args.study is not None:
            raise _UsageError("--study needs --trace <run_dir>")
        return render(graph, "markdown")
    if args.study is None:
        raise _UsageError("--trace needs --study <hash>")
    run = load_run(args.trace)
    matches = [s for s in run.studies if s.study_hash == args.study]
    if not matches:
        raise _UsageError(f"study {args.study!r} is not in {args.trace}")
    return render(graph, "markdown", trace=matches[0], trace_calls=run.calls)


def main(argv: Sequence[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    try:
        if args_list[:1] == ["diff"]:
            args = _diff_parser().parse_args(args_list[1:])
            text = render_diff(load_graph(args.old), load_graph(args.new))
        else:
            args = _render_parser().parse_args(args_list)
            text = _render(args)
        if args.out is None:
            sys.stdout.write(text)
        else:
            args.out.write_bytes(text.encode("utf-8"))
    except (GraphError, RunLogError, OSError, _UsageError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
