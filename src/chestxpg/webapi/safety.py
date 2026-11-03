"""Path-parameter checks (decision 0013; decision 0008 safe-ID rule). A request names a
registered graph, a run folder or a study by ID only; anything else is 404, with no detail
about the file system."""

import re
from pathlib import Path

from fastapi import HTTPException

from chestxpg.graph.errors import GraphError
from chestxpg.graph.io import check_graph_id
from chestxpg.graph.registry import GraphRegistry
from chestxpg.tracing.writers import MANIFEST_FILE

# A run folder name: one path segment, no leading dot (no "." / ".." / hidden folders).
RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
# Logs carry study hashes only: 64 hex digits (decisions 0011, 0014).
STUDY_HASH = re.compile(r"[0-9a-f]{64}")


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")


def registered_graph_id(registry: GraphRegistry, graph_id: str) -> str:
    """`graph_id` if it is safe (decision 0008) and registered."""
    try:
        check_graph_id(graph_id)
    except GraphError:
        raise not_found("graph") from None
    if graph_id not in registry.ids():
        raise not_found("graph")
    return graph_id


def run_names(runs_dir: Path) -> list[str]:
    """The run folders: immediate children of `runs_dir` with a valid name and a manifest,
    sorted. Symbolic links are not followed."""
    if not runs_dir.is_dir():
        return []
    return sorted(
        child.name
        for child in runs_dir.iterdir()
        if RUN_NAME.fullmatch(child.name)
        and ".." not in child.name
        and child.is_dir()
        and not child.is_symlink()
        and (child / MANIFEST_FILE).is_file()
    )


def run_dir(runs_dir: Path, run: str) -> Path:
    """The folder of run `run`, which must be one of `run_names(runs_dir)`."""
    if not RUN_NAME.fullmatch(run) or ".." in run or run not in run_names(runs_dir):
        raise not_found("run")
    return runs_dir / run


def checked_study_hash(value: str) -> str:
    """`value` if it is a study hash (64 lowercase hex)."""
    if not STUDY_HASH.fullmatch(value):
        raise not_found("study")
    return value
