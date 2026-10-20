"""Regenerate the viz golden files: `render(graph, "markdown")` of every validator valid
fixture graph (the §4.4 backbone and allowed changes) and of the §3.1 example.

Run from the repo root after an intended change to the renderer, then review the diff:

    uv run python tests/fixtures/viz/build_golden.py
"""

from pathlib import Path

from chestxpg.graph import load_graph
from chestxpg.viz import render

HERE = Path(__file__).resolve().parent
GRAPHS = HERE.parent / "graphs" / "valid"
NAMES = [
    "backbone",
    "merged_lungs",
    "split_pleura",
    "reordered_regions",
    "no_quality_check",
    "verifier_v2",
    "final_check_f2",
    "decide_zoom_record_loop",
    "spec_3_1_example",  # a partial graph: dangling edge, no START/END
]


def golden_path(name: str) -> Path:
    return HERE / f"{name}.md"


def build() -> list[Path]:
    written = []
    for name in NAMES:
        path = golden_path(name)
        path.write_bytes(render(load_graph(GRAPHS / f"{name}.json"), "markdown").encode("utf-8"))
        written.append(path)
    return written


if __name__ == "__main__":
    print(f"wrote {len(build())} golden files under {HERE}")
