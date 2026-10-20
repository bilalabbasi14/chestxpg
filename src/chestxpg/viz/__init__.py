"""Graph rendering to Markdown with an embedded Mermaid diagram, trace overlay and structural
diff (spec §3.1-3.2, §7.4, §11.6, §14 M3)."""

from chestxpg.viz.diff import GraphDiff, graph_diff, render_diff
from chestxpg.viz.render import md_cell, mermaid_text, render

__all__ = ["GraphDiff", "graph_diff", "md_cell", "mermaid_text", "render", "render_diff"]
