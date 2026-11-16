"""Graph rendering: Markdown with a Mermaid diagram, node table and the C8 edge table
(spec §3.1-3.2, §7.4, §14 M3)."""

import html
import json
import re
from typing import Any

import pytest

from chestxpg.graph import Graph, graph_sha256
from chestxpg.viz import render
from tests.unit.viz.conftest import golden, graph, mermaid_block, section, table_rows

NAMES = golden().NAMES

# A Mermaid node line: safe id, shape, a quoted label with no raw quote or newline.
NODE_LINE = re.compile(r'^    [nm]\d+(\(\["|\["|\{"|\[/")[^"\n]*("\]\)|"\]|"\}|"/\])$')
EDGE_LINE = re.compile(r'^    [nm]\d+ (-->|-\.->)\|"[^"\n]*"\| [nm]\d+$')
LABEL = re.compile(r'"([^"]*)"')
SAFE_LABEL = re.compile(r"^(?:[A-Za-z0-9 _.,:=+/-]|#\d+;|<br/>)*$")


def _markdown(name: str) -> str:
    return render(graph(name), "markdown")


# ---------------------------------------------------------------------------
# golden files
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_output_matches_the_golden_file(name: str) -> None:
    expected = golden().golden_path(name).read_bytes().decode("utf-8")

    assert _markdown(name) == expected, (
        "regenerate with: uv run python tests/fixtures/viz/build_golden.py"
    )


@pytest.mark.parametrize("name", NAMES)
def test_two_renders_are_byte_identical(name: str) -> None:
    assert _markdown(name).encode() == _markdown(name).encode()


# ---------------------------------------------------------------------------
# content
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_every_node_and_edge_is_in_the_diagram_and_the_tables(name: str) -> None:
    g = graph(name)
    md = _markdown(name)
    diagram = mermaid_block(md)
    node_lines = [line for line in diagram.splitlines() if NODE_LINE.match(line)]
    edge_lines = [line for line in diagram.splitlines() if EDGE_LINE.match(line)]

    assert len([line for line in node_lines if line.lstrip().startswith("n")]) == len(g.nodes)
    assert len(edge_lines) == len(g.edges)
    for node in g.nodes:
        assert any(node.id in html.unescape(_decode(line)) for line in node_lines), node.id
    nodes_table = table_rows(section(md, "Nodes"))
    edges_table = table_rows(section(md, "Edges (C8 edge-text audit)"))
    assert len(nodes_table) == 2 + len(g.nodes)  # header + separator
    assert len(edges_table) == 2 + len(g.edges)
    cell = _markdown_cell
    for node, row in zip(g.nodes, nodes_table[2:], strict=True):
        assert f"| {cell(node.id)} | {cell(node.type.value)} |" in row
    for edge, row in zip(g.edges, edges_table[2:], strict=True):
        assert f"| {cell(edge.source)} | {cell(edge.target)} | {cell(edge.relation)} |" in row


def test_header_shows_identity_hashes_budget_cycle_policy_and_coverage() -> None:
    g = graph("spec_3_1_example")
    header = _markdown("spec_3_1_example").split("```mermaid")[0]

    for expected in [
        g.graph_id,
        graph_sha256(g),
        "vocab-1.0.0 (frozen; sha256 recorded)",
        "schema_version",
        "1.1",
        "&lt;set from P0&gt;",  # placeholders shown as-is (escaped for Markdown)
        "&lt;computed&gt;",
        "allow_cycles",
        "max_revisits_per_node",
        "airway&#95;mediastinum",
    ]:
        assert expected in header, expected


def test_node_labels_show_key_parameters() -> None:
    labels = [_decode(line) for line in mermaid_block(_markdown("backbone")).splitlines()]
    text = "\n".join(labels)

    for expected in ["covers: lung_right", "input: full_image", "variant: V1_independent_support"]:
        assert expected in text, expected
    assert "crop: crop:right" in text and "concept: AIR_LEAK" in text  # ZOOM
    assert "k: 3" in text  # PROBE


def test_node_shapes_and_classes_by_kind() -> None:
    diagram = mermaid_block(_markdown("backbone"))

    assert re.search(r'^    n0\(\["start', diagram, re.M)  # START: stadium
    assert re.search(r'^    n\d+\{"decide_heart', diagram, re.M)  # DECIDE: rhombus
    assert re.search(r'^    n\d+\[/"zoom_lung_right', diagram, re.M)  # optional
    assert re.search(r'^    n\d+\["verify', diagram, re.M)  # mandatory backbone
    for cls in ["startend", "mandatory", "decide", "optional"]:
        assert f"classDef {cls} " in diagram


def test_conditional_edges_are_marked_and_their_condition_is_in_the_table() -> None:
    md = _markdown("backbone")
    diagram = mermaid_block(md)
    g = graph("backbone")
    conditional = [i for i, e in enumerate(g.edges, start=1) if e.condition]

    dotted = [line for line in diagram.splitlines() if " -.->" in line]
    assert len(dotted) == len(conditional)
    assert all(f"E{i}" in _decode(line) for i, line in zip(conditional, dotted, strict=True))
    edges = section(md, "Edges (C8 edge-text audit)")
    for e in g.edges:
        if e.condition:
            assert _markdown_cell(e.condition) in edges


def test_mermaid_format_returns_only_the_diagram() -> None:
    diagram = render(graph("backbone"), "mermaid")

    assert diagram.startswith("flowchart TD\n")
    assert "```" not in diagram and "## Nodes" not in diagram
    assert diagram == mermaid_block(_markdown("backbone")) + "\n"


def test_dangling_edge_targets_are_drawn_and_reported() -> None:
    md = _markdown("spec_3_1_example")

    problems = section(md, "Problems")
    assert "zoom&#95;pleura&#95;left" in problems
    assert re.search(r'^    m0\["', mermaid_block(md), re.M)


# ---------------------------------------------------------------------------
# hostile strings
# ---------------------------------------------------------------------------

HOSTILE = [
    'a"b',
    "x]y[z",
    "p|q",
    "b`t`",
    "new\nline",
    "#hash;",
    "%%comment",
    "end",
    "<script>alert(1)</script>",
    "a-->b",
    "c;d{e}",
    "x & y",
    "*bold* _it_ \\slash",
]


def _hostile_graph() -> Graph:
    data: dict[str, Any] = json.loads(graph("backbone").model_dump_json())
    ids = [n["id"] for n in data["nodes"]]
    rename = dict(zip(ids[1 : 1 + len(HOSTILE)], HOSTILE, strict=False))
    for node in data["nodes"]:
        node["id"] = rename.get(node["id"], node["id"])
    for i, edge in enumerate(data["edges"]):
        edge["source"] = rename.get(edge["source"], edge["source"])
        edge["target"] = rename.get(edge["target"], edge["target"])
        edge["guidance"] = HOSTILE[i % len(HOSTILE)] + " | guidance"
        edge["pitfalls"] = "pit " + HOSTILE[(i + 3) % len(HOSTILE)]
    data["graph_id"] = "hostile"
    return Graph.model_validate(data)


def _decode(line: str) -> str:
    """Mermaid label text with entity codes (#34;) and <br/> decoded."""
    text = " ".join(LABEL.findall(line))
    text = re.sub(r"#(\d+);", lambda m: chr(int(m.group(1))), text)
    return text.replace("<br/>", "\n")


def _markdown_cell(text: str) -> str:
    """How a cell holds `text`: HTML-escaped, newlines as <br>."""
    from chestxpg.viz.render import md_cell

    return md_cell(text)


def test_hostile_strings_keep_the_mermaid_syntax_valid() -> None:
    diagram = mermaid_block(render(_hostile_graph(), "markdown"))
    body = [line for line in diagram.splitlines()[1:] if line.strip()]

    statements = [
        line
        for line in body
        if not line.lstrip().startswith(("classDef ", "class ", "linkStyle ", "%%"))
    ]
    for line in statements:
        assert NODE_LINE.match(line) or EDGE_LINE.match(line), line
        for label in LABEL.findall(line):
            assert SAFE_LABEL.match(label), label
    decoded = "\n".join(_decode(line) for line in statements)
    for hostile in HOSTILE:
        assert hostile in decoded, hostile  # escaped, not lost


def test_hostile_strings_do_not_break_the_markdown_tables() -> None:
    md = render(_hostile_graph(), "markdown")

    for title in ["Nodes", "Edges (C8 edge-text audit)"]:
        rows = table_rows(section(md, title))
        cells = {row.count("|") for row in rows}
        assert len(cells) == 1, (title, cells)  # every row has the header's column count
    edges = section(md, "Edges (C8 edge-text audit)")
    restored = html.unescape(edges.replace("<br>", "\n"))
    for hostile in HOSTILE:
        assert f"{hostile} | guidance" in restored  # full text, nothing truncated
    assert "<script>" not in md


def test_full_edge_text_is_never_truncated() -> None:
    data: dict[str, Any] = json.loads(graph("backbone").model_dump_json())
    long_text = "Re-examine the right lung. " * 40
    data["edges"][3]["guidance"] = long_text
    md = render(Graph.model_validate(data), "markdown")

    assert _markdown_cell(long_text) in section(md, "Edges (C8 edge-text audit)")


@pytest.mark.xfail(strict=True, reason="SECOND_READ has no target concepts yet")
def test_a_second_read_label_shows_its_target_concepts() -> None:
    data = graph("backbone").model_dump(mode="json")
    data["nodes"].append(
        {"id": "second_read", "type": "SECOND_READ", "concepts": ["BIG_HEART", "LUNG_SPOT"]}
    )
    labels = [_decode(line) for line in render(Graph.model_validate(data), "mermaid").splitlines()]

    assert "concepts: BIG_HEART, LUNG_SPOT" in "\n".join(labels)
