"""The pre-registered TEST analysis (pre-registration A-0 v1.0 §6-§8; spec v0.8 §11.1, §11.3,
§9.3; decision 0026).

    uv run python scripts/analyse_test.py --scores <scores.jsonl> \\
        --run D=<dir>[,<dir>] --run B=<dir>[,<dir>] [--manifest <manifest_test.csv>] \\
        [--swap-scores <scores.jsonl>] --out <analysis.json> [--resamples 10000] \\
        [--seed 20261130]

Inputs:
- `--scores`: scripts/score_reports.py's per-study scores of arms A, B and D on TEST (GREEN,
  CheXbert and, if run, RadGraph);
- `--run ARM=<dirs>`: the TEST run logs of D and B (a run and its continuations), for realised
  calls per study (the matched-calls analysis);
- `--manifest`: the TEST manifest, for the normal/abnormal strata (exploratory);
- `--swap-scores`: the scores of D's reports re-rendered with the second lexicon (arm D in that
  file) and of B, for the lexicon-swap sensitivity.

What it computes, as pre-registered:
1. Primary: mean paired GREEN significant errors D - B on the complete-case studies (GREEN
   parsed in both), 95% percentile bootstrap CI (resamples over studies, seeded), Wilcoxon
   signed-rank; H2 supported iff the CI lies below 0.
2. Robustness rule: CheXbert primary asserted disagreements (lower better) and RadGraph F1
   (higher better) must point the same way as GREEN for a significant result to be robust;
   CheXbert only if RadGraph scores are absent.
3. Trade-off: GREEN categories (a)-(d), D - B, bootstrap p-values on the same resamples,
   Holm-adjusted; flags a Holm-significant increase alongside a primary improvement, and the
   H2 #2 pattern (fewer misses with a Holm-significant increase in false findings).
4. Matched calls: if mean realised calls differ by more than 10%, the primary statistic on the
   studies whose calls differ by at most 1; not estimable under 50 studies; "disappears" if the
   subset CI includes 0 and its mean is less than half the full-sample mean in magnitude.
5. Arm A, descriptive: D - A and B - A.
6. Missing data: unparsed GREEN per arm; if more than 5% of pairs are lost, a sensitivity with
   unparsed values replaced by the arm's mean.
7. Lexicon swap (if given): per evaluator, D(second) - D(first) and D - B under each lexicon;
   phrasing-dependent if the sign differs or the CI excludes 0 under one lexicon only.

Output: one JSON file of aggregate numbers (no study hashes). The screen shows the same
aggregates. Every input holds only study hashes and numbers; the output path must be outside
the repository like every result.
"""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from chestxpg.arms import load_agent_run
from chestxpg.evaluation.contrasts import (
    ALPHA,
    Contrast,
    contrast,
    holm,
    paired_studies,
    resample_indices,
)
from chestxpg.tracing import load_run

REPO_ROOT = Path(__file__).resolve().parent.parent
GREEN, CHEXBERT, RADGRAPH = "green", "chexbert", "radgraph"
PRIMARY = "significant_errors"
UNPARSED = "unparsed"
CATEGORIES = ("false_finding", "missed_finding", "location_laterality", "severity")
CHEXBERT_ERRORS = "primary.errors"
RADGRAPH_F1 = "radgraph_f1"
CALL_GAP = 0.10  # spec v0.8 §9.3 item 2
MATCH_WITHIN = 1
MATCH_MIN = 50
MISSING_LIMIT = 0.05
DEFAULT_RESAMPLES = 10_000
DEFAULT_SEED = 20261130

Values = dict[str, float | None]


class AnalysisError(Exception):
    """The inputs cannot be analysed; the message names no study."""


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------


def read_scores(path: Path) -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    """evaluator -> arm -> study -> measures."""
    table: dict[str, dict[str, dict[str, dict[str, Any]]]] = defaultdict(lambda: defaultdict(dict))
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            try:
                row = json.loads(line)
                if row.get("simulated"):
                    raise AnalysisError(f"line {number}: a simulated score")
                table[row["evaluator"]][row["arm"]][row["study_hash"]] = row["measures"]
            except (json.JSONDecodeError, KeyError, TypeError):
                raise AnalysisError(f"{path.name}: line {number} is not a score row") from None
    return table


def measure(
    table: Mapping[str, Mapping[str, Mapping[str, Mapping[str, Any]]]],
    evaluator: str,
    arm: str,
    name: str,
) -> Values:
    """study -> value; GREEN values of an unparsed output are None (missing, never zero)."""
    rows = table.get(evaluator, {}).get(arm, {})
    out: Values = {}
    for study, measures in rows.items():
        value = measures.get(name)
        if evaluator == GREEN and measures.get(UNPARSED) == 1:
            value = None
        out[study] = None if value is None else float(value)
    return out


def realised_calls(arm: str, run_dirs: Sequence[Path]) -> dict[str, int]:
    """study -> realised calls (every attempt) over a run and its continuations."""
    calls: dict[str, int] = {}
    for run_dir in run_dirs:
        if arm == "D":
            for study in load_run(run_dir).studies:
                calls[study.study_hash] = study.totals.calls
        elif arm == "B":
            for agent_study in load_agent_run(run_dir).studies:
                calls[agent_study.study_hash] = agent_study.totals.calls
        else:
            raise AnalysisError(f"--run: realised calls are read for D and B, not {arm}")
    return calls


# ---------------------------------------------------------------------------
# analyses
# ---------------------------------------------------------------------------


def _contrast(x: Values, y: Values, studies: Sequence[str], seed: int, resamples: int) -> Contrast:
    return contrast(x, y, studies, resample_indices(len(studies), resamples, seed))


def primary(table: Any, seed: int, resamples: int) -> tuple[list[str], dict[str, Any]]:
    d, b = measure(table, GREEN, "D", PRIMARY), measure(table, GREEN, "B", PRIMARY)
    studies = paired_studies(d, b)
    if len(studies) < 2:
        raise AnalysisError("fewer than two complete-case studies for D - B")
    result = _contrast(d, b, studies, seed, resamples)
    return studies, {
        **result.as_dict(),
        "supported": result.ci_high < 0,
        "significant": result.excludes_zero,
        "studies_scored": {"D": len(d), "B": len(b)},
    }


def robustness(table: Any, main: Mapping[str, Any], seed: int, resamples: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    chex_d, chex_b = (measure(table, CHEXBERT, arm, CHEXBERT_ERRORS) for arm in ("D", "B"))
    chex_studies = paired_studies(chex_d, chex_b)
    out["chexbert"] = _contrast(chex_d, chex_b, chex_studies, seed, resamples).as_dict()
    rad_d, rad_b = (measure(table, RADGRAPH, arm, RADGRAPH_F1) for arm in ("D", "B"))
    rad_studies = paired_studies(rad_d, rad_b)
    out["radgraph"] = (
        _contrast(rad_d, rad_b, rad_studies, seed, resamples).as_dict() if rad_studies else None
    )
    if not main["significant"]:
        out["verdict"] = "not applicable (primary not significant)"
        return out
    direction = math.copysign(1, main["mean"])  # -1: D fewer errors
    agree = [math.copysign(1, out["chexbert"]["mean"]) == direction if out["chexbert"]["mean"]
             else False]  # fmt: skip
    if out["radgraph"] is not None:
        rad = out["radgraph"]["mean"]
        agree.append(bool(rad) and math.copysign(1, rad) == -direction)  # higher F1 is better
    else:
        out["note"] = "RadGraph F1 unavailable: CheXbert only"
    out["verdict"] = "robust" if all(agree) else "evaluator-dependent"
    return out


def trade_off(
    table: Any, studies: Sequence[str], main: Mapping[str, Any], seed: int, resamples: int
) -> dict[str, Any]:
    indices = resample_indices(len(studies), resamples, seed)
    results = {}
    for category in CATEGORIES:
        d, b = measure(table, GREEN, "D", category), measure(table, GREEN, "B", category)
        if any(d.get(s) is None or b.get(s) is None for s in studies):
            raise AnalysisError(f"GREEN category {category} missing for a complete-case study")
        results[category] = contrast(d, b, studies, indices)
    adjusted = holm({c: r.p_bootstrap for c, r in results.items()})
    rows = {
        c: {
            **r.as_dict(),
            "p_holm": adjusted[c],
            "holm_increase": adjusted[c] < ALPHA and r.mean > 0,
        }
        for c, r in results.items()
    }
    increases = [c for c, row in rows.items() if row["holm_increase"]]
    return {
        "categories": rows,
        "trade_off": bool(main["supported"] and increases),
        "increased": increases,
        "h2_against_2": rows["missed_finding"]["mean"] < 0
        and rows["false_finding"]["holm_increase"],
    }


def matched_calls(
    table: Any,
    studies: Sequence[str],
    main: Mapping[str, Any],
    calls: Mapping[str, Mapping[str, int]],
    seed: int,
    resamples: int,
) -> dict[str, Any]:
    d_calls, b_calls = calls["D"], calls["B"]
    common = [s for s in studies if s in d_calls and s in b_calls]
    if not common:
        raise AnalysisError("no complete-case study has realised calls for both D and B")
    mean_d = sum(d_calls[s] for s in common) / len(common)
    mean_b = sum(b_calls[s] for s in common) / len(common)
    gap = (mean_b - mean_d) / mean_d if mean_d else math.inf
    out: dict[str, Any] = {"mean_calls": {"D": mean_d, "B": mean_b}, "relative_gap": gap}
    if abs(gap) <= CALL_GAP:
        out["run"] = False
        return out
    out["run"] = True
    subset = [s for s in common if abs(d_calls[s] - b_calls[s]) <= MATCH_WITHIN]
    out["matched_studies"] = len(subset)
    if len(subset) < MATCH_MIN:
        out["estimable"] = False
        return out
    d, b = measure(table, GREEN, "D", PRIMARY), measure(table, GREEN, "B", PRIMARY)
    result = _contrast(d, b, subset, seed, resamples)
    out["estimable"] = True
    out["contrast"] = result.as_dict()
    out["disappears"] = bool(
        main["significant"]
        and not result.excludes_zero
        and abs(result.mean) < abs(main["mean"]) / 2
    )
    return out


def descriptive_a(table: Any, seed: int, resamples: int) -> dict[str, Any]:
    out = {}
    a = measure(table, GREEN, "A", PRIMARY)
    for arm in ("D", "B"):
        x = measure(table, GREEN, arm, PRIMARY)
        studies = paired_studies(x, a)
        out[f"{arm}-A"] = _contrast(x, a, studies, seed, resamples).as_dict() if studies else None
    return out


def missing(table: Any, studies: Sequence[str], seed: int, resamples: int) -> dict[str, Any]:
    unparsed = {
        arm: sum(m.get(UNPARSED) == 1 for m in table.get(GREEN, {}).get(arm, {}).values())
        for arm in ("A", "B", "D")
    }
    d, b = measure(table, GREEN, "D", PRIMARY), measure(table, GREEN, "B", PRIMARY)
    both = sorted(d.keys() & b.keys())
    lost = (len(both) - len(studies)) / len(both) if both else 0.0
    out: dict[str, Any] = {"unparsed": unparsed, "pairs_lost": lost}
    if lost > MISSING_LIMIT:
        filled = {}
        for name, values in (("D", d), ("B", b)):
            present = [v for v in values.values() if v is not None]
            mean = sum(present) / len(present)
            filled[name] = {s: (mean if v is None else v) for s, v in values.items()}
        out["mean_imputed"] = _contrast(filled["D"], filled["B"], both, seed, resamples).as_dict()
    return out


def strata(table: Any, studies: Sequence[str], manifest: Path, seed: int, resamples: int) -> Any:
    with manifest.open(encoding="utf-8", newline="") as handle:
        try:
            stratum = {row["study_hash"]: row["stratum"] for row in csv.DictReader(handle)}
        except KeyError:
            raise AnalysisError("--manifest: no study_hash and stratum columns") from None
    d, b = measure(table, GREEN, "D", PRIMARY), measure(table, GREEN, "B", PRIMARY)
    out = {}
    for name in sorted({stratum[s] for s in studies if s in stratum}):
        own = [s for s in studies if stratum.get(s) == name]
        out[name] = _contrast(d, b, own, seed, resamples).as_dict() if len(own) > 1 else None
    return out


def lexicon_swap(table: Any, swapped: Any, seed: int, resamples: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    names = {GREEN: PRIMARY, CHEXBERT: CHEXBERT_ERRORS, RADGRAPH: RADGRAPH_F1}
    for evaluator, name in names.items():
        first_d = measure(table, evaluator, "D", name)
        second_d = measure(swapped, evaluator, "D", name)
        b = measure(table, evaluator, "B", name)
        if not first_d or not second_d:
            out[evaluator] = None
            continue
        within = paired_studies(second_d, first_d)
        under_first, under_second = paired_studies(first_d, b), paired_studies(second_d, b)
        c1 = _contrast(first_d, b, under_first, seed, resamples) if under_first else None
        c2 = _contrast(second_d, b, under_second, seed, resamples) if under_second else None
        dependent = None
        if c1 is not None and c2 is not None:
            dependent = (math.copysign(1, c1.mean) != math.copysign(1, c2.mean)) or (
                c1.excludes_zero != c2.excludes_zero
            )
        out[evaluator] = {
            "within_D": _contrast(second_d, first_d, within, seed, resamples).as_dict(),
            "D-B_first": c1.as_dict() if c1 else None,
            "D-B_second": c2.as_dict() if c2 else None,
            "phrasing_dependent": dependent,
        }
    return out


# ---------------------------------------------------------------------------
# the script
# ---------------------------------------------------------------------------


def _runs(values: Sequence[str]) -> dict[str, list[Path]]:
    runs: dict[str, list[Path]] = {}
    for value in values:
        arm, _, dirs = value.partition("=")
        if arm not in ("D", "B") or not dirs:
            raise AnalysisError("--run: give D=<dir>[,<dir>] or B=<dir>[,<dir>]")
        runs[arm] = [Path(d) for d in dirs.split(",") if d]
    return runs


def analyse(
    scores: Path,
    runs: Mapping[str, Sequence[Path]],
    *,
    manifest: Path | None = None,
    swap_scores: Path | None = None,
    seed: int = DEFAULT_SEED,
    resamples: int = DEFAULT_RESAMPLES,
) -> dict[str, Any]:
    table = read_scores(scores)
    studies, main = primary(table, seed, resamples)
    calls = {arm: realised_calls(arm, dirs) for arm, dirs in runs.items()}
    if set(calls) != {"D", "B"}:
        raise AnalysisError("--run: give the run logs of both D and B")
    result: dict[str, Any] = {
        "preregistration": "A-0 v1.0",
        "seed": seed,
        "resamples": resamples,
        "primary": main,
        "robustness": robustness(table, main, seed, resamples),
        "trade_off": trade_off(table, studies, main, seed, resamples),
        "matched_calls": matched_calls(table, studies, main, calls, seed, resamples),
        "arm_A": descriptive_a(table, seed, resamples),
        "missing": missing(table, studies, seed, resamples),
    }
    if manifest is not None:
        result["strata"] = strata(table, studies, manifest, seed, resamples)
    if swap_scores is not None:
        result["lexicon_swap"] = lexicon_swap(table, read_scores(swap_scores), seed, resamples)
    return result


def _line(name: str, c: Mapping[str, Any] | None) -> str:
    if c is None:
        return f"  {name}: none"
    return (
        f"  {name}: n {c['n']}, mean {c['mean']:+.3f} (95% CI {c['ci_low']:+.3f} to "
        f"{c['ci_high']:+.3f}), Wilcoxon p {c['wilcoxon_p']:.4f}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The pre-registered TEST analysis.")
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--run", action="append", default=[], help="D=<dirs> or B=<dirs>")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--swap-scores", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--resamples", type=int, default=DEFAULT_RESAMPLES)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    if args.out.resolve().is_relative_to(REPO_ROOT.resolve()):
        print("error: --out is inside the repository; results live outside it", file=sys.stderr)
        return 2
    if args.out.exists():
        print("error: --out exists; results are never overwritten", file=sys.stderr)
        return 2
    try:
        result = analyse(
            args.scores,
            _runs(args.run),
            manifest=args.manifest,
            swap_scores=args.swap_scores,
            seed=args.seed,
            resamples=args.resamples,
        )
    except AnalysisError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    args.out.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
    main_result = result["primary"]
    print("primary (GREEN significant errors per study, D - B, complete case):")
    print(_line("D - B", main_result))
    print(f"  H2 supported: {main_result['supported']}")
    print(f"  robustness: {result['robustness']['verdict']}")
    print(f"  trade-off: {result['trade_off']['trade_off']} {result['trade_off']['increased']}")
    matched = result["matched_calls"]
    print(f"  matched calls: run {matched['run']}, gap {matched['relative_gap']:+.3f}")
    for name, c in result["arm_A"].items():
        print(_line(name, c))
    print(f"  GREEN unparsed: {result['missing']['unparsed']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
