"""The diagnostics as plain-text tables (decision 0019). Everything printed comes from the
report, whose strings are all from closed sets."""

from collections.abc import Sequence

from chestxpg.diagnostics.report import Diagnostics, Stats


def _number(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "-"
    return f"{value:.{digits}f}".rstrip("0").rstrip(".") if digits else str(round(value))


def _stats(s: Stats) -> list[str]:
    return [str(s.n), _number(s.mean), _number(s.median), _number(s.p95), _number(s.max)]


def _table(title: str, header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["", title]
    if not rows:
        return [*lines, "  (none)"]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(header)]
    lines.append("  " + "  ".join(h.ljust(w) for h, w in zip(header, widths, strict=True)))
    lines += ["  " + "  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)) for r in rows]
    return lines


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{key} {n}" for key, n in sorted(counts.items())) or "-"


def render_text(report: Diagnostics) -> str:
    run = report.run
    lines = [
        "run diagnostics",
        f"  arm {run.arm}, split {run.split}: {run.studies} studies, {run.calls} calls, "
        f"{run.decisions} decisions, {run.log_problems} log problems",
    ]
    lines += _table(
        "calls per node and template",
        ["node", "type", "template", "calls", "ok", "parse_fail", "refused", "error",
         "budget_exhausted", "latency mean", "p95", "tokens in", "tokens out"],
        [
            [r.node, r.node_type, r.template, str(r.calls), str(r.status.get("ok", 0)),
             str(r.status.get("parse_fail", 0)), str(r.status.get("refused", 0)),
             str(r.status.get("error", 0)), str(r.status.get("budget_exhausted", 0)),
             _number(r.latency_s.mean), _number(r.latency_s.p95),
             _number(r.tokens_in_mean, 1), _number(r.tokens_out_mean, 1)]
            for r in sorted(report.calls, key=lambda r: (r.node, r.template))
        ],
    )  # fmt: skip
    lines += _table(
        "parse failures by reason (call: the whole call failed; item: one item was dropped)",
        ["level", "node", "template", "reason", "field", "count"],
        [
            [r.level, r.node, r.template, r.reason, r.field or "-", str(r.count)]
            for r in sorted(
                report.parse_failures,
                key=lambda r: (r.level, r.node, r.template, r.reason, r.field or ""),
            )
        ],
    )
    lines += _table(
        "answers by node, concept and field",
        ["node", "concept", "field", "value", "count"],
        [
            [r.node, r.concept, r.field, r.value, str(r.count)]
            for r in sorted(report.enums, key=lambda r: (r.node, r.concept, r.field, r.value))
        ],
    )
    lines += _table(
        "decisions",
        ["node", "visits", "guidance calls", "guidance_fail", "advice_discarded",
         "invalid_choice", "chosen", "suggested"],
        [
            [r.node, str(r.visits), str(r.guidance_calls), str(r.guidance_fail),
             str(r.advice_discarded), str(r.invalid_choice), _counts(r.chosen),
             _counts(r.suggested)]
            for r in report.decisions
        ],
    )  # fmt: skip
    other = report.other
    lines += _table(
        f"OTHER entries: {other.other} of {other.entries} (rate {_number(other.rate)})",
        ["node", "OTHER", "entries"],
        [
            [node, str(share.other), str(share.entries)]
            for node, share in sorted(other.by_node.items())
        ],
    )
    lines += _table(
        "concept_unmapped by node",
        ["node", "count"],
        [[node, str(n)] for node, n in sorted(report.concept_unmapped.items())],
    )
    failed = report.final_check_failed
    lines += _table(
        f"final_check_failed: {failed.studies} of {run.studies} studies",
        ["check", "count"],
        [[check, str(n)] for check, n in sorted(failed.by_check.items())],
    )
    floor = report.budget_floor
    lines += _table(
        f"budget_floor: {floor.studies} of {run.studies} studies",
        ["node", "count"],
        [[node, str(n)] for node, n in sorted(floor.by_node.items())],
    )
    timing = report.timing
    lines += _table(
        "timing",
        ["measure", "n", "mean", "median", "p95", "max"],
        [
            ["study wall clock (s)", *_stats(timing.study_wall_clock_s)],
            ["calls per study", *_stats(timing.calls_per_study)],
            ["call latency (s)", *_stats(timing.latency_s)],
        ],
    )
    return "\n".join(lines) + "\n"
