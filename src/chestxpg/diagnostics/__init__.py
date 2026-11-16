"""Run diagnostics (decision 0019): per node and template, call counts, parse failures by
reason and schema field, answer distributions, decisions, OTHER rate, unmapped concepts,
final-check failures, budget floors and timing, from a run's logs. Every printed string comes
from a closed set; no reply text, ID, hash or path is ever printed.

It imports `executor` (the runners' own parsing, replayed), `tracing`, `validation`, `vocab`
and `state`; nothing imports it.
"""

from chestxpg.diagnostics.report import Diagnostics, DiagnosticsError, diagnose
from chestxpg.diagnostics.text import render_text

__all__ = ["Diagnostics", "DiagnosticsError", "diagnose", "render_text"]
