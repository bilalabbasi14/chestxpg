"""P2 gate noise: the false-accept rate of the gate under null edits, as a function of the margin
m (spec v0.8 §7.5, §12.2 cut 2, §14 M6; researcher decision 2026-11-25, P2-design).

    uv run python scripts/p2_gate_noise.py --sample <manifest_p2.csv> \\
        --incumbent <score dir of seed-v1 on the sample> \\
        --edit <score dir of null edit 1> [--edit ...] [--draws 1000] [--json]

**Differences.** For each null edit, d_i = errors(edit) - errors(incumbent) per study, errors
being CheXbert's false plus missed findings under the gate's primary rule (`primary.errors`).
A null-edit run covers only the studies whose incumbent run called guidance; every other study
has d_i = 0, as its outputs are the incumbent's (the edited text is read by guidance only).

**The gate as it will run, criterion 1** (guards and cost left out: §20 #11 is open, and
leaving them out can only overstate false accepts). Per VAL draw of 400 studies from the
sample, in a random order:
1. cut 2's screen: the first 100 studies; rejected unless their mean d is below 0;
2. otherwise the full draw: the one-sided 95% percentile paired-bootstrap upper bound U of
   mean(d) (2,000 resamples); accepted at margin m when U < -m; ties are never accepted.

**Result.** The false-accept rate (accepted / (edits x draws)) for each m of a grid, with its
Wilson 95% interval; the smallest m with a rate of at most 0.05; and RQ1 is reported not
testable when that m exceeds 0.10 errors per study.

Draws of 400 from 800 overlap heavily, so the draw-to-draw spread is understated (a stated
limitation). Everything is seeded. Counts and rates only: never study IDs or hashes.
"""

import argparse
import bisect
import json
import math
import random
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chestxpg.data import DataFileError
from chestxpg.data.references import read_manifest

SCORES_FILE = "scores.jsonl"
EVALUATOR, MEASURE = "chexbert", "primary.errors"
VAL_SIZE = 400  # spec §20 #11: VAL >= 400
SCREEN_SIZE = 100  # cut 2 (§20 #49)
BOOTSTRAP = 2000
LEVEL = 0.95  # one-sided upper bound (§7.5 criterion 1)
TARGET = 0.05  # the null-edit false-accept target (§7.5)
NOT_TESTABLE_ABOVE = 0.10  # P2-design
MARGINS = tuple(round(0.01 * i, 2) for i in range(0, 31))  # 0.00 ... 0.30
SEED = 20261125


class Refused(Exception):
    pass


@dataclass(frozen=True)
class Gate:
    screened_out: bool
    upper: float | None  # U, when the full draw was scored


def read_errors(score_dir: Path) -> dict[str, int]:
    """Study hash -> the gate's error count, from one score directory's CheXbert rows."""
    path = score_dir / SCORES_FILE
    errors: dict[str, int] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        row = json.loads(line)
        if row.get("evaluator") != EVALUATOR:
            continue
        value = row["measures"].get(MEASURE)
        if not isinstance(value, int):
            raise DataFileError(f"{path.name}: line {number}: no {MEASURE}")
        if row["study_hash"] in errors:
            raise DataFileError(f"{path.name}: line {number}: a study is scored twice")
        errors[row["study_hash"]] = value
    if not errors:
        raise DataFileError(f"{path.name}: no {EVALUATOR} scores")
    return errors


def differences(
    studies: Sequence[str], incumbent: Mapping[str, int], edit: Mapping[str, int]
) -> list[int]:
    """d per study of the sample: the edit's errors minus the incumbent's where the edit ran,
    0 elsewhere."""
    missing = set(studies) - set(incumbent)
    if missing:
        raise Refused(f"the incumbent's scores miss {len(missing)} studies of the sample")
    if set(edit) - set(studies):
        raise Refused("a null edit is scored on a study outside the sample")
    return [edit[s] - incumbent[s] if s in edit else 0 for s in studies]


def _binomial_cdf(n: int, p: float) -> list[float]:
    cdf, total = [], 0.0
    for k in range(n + 1):
        total += math.comb(n, k) * p**k * (1 - p) ** (n - k)
        cdf.append(total)
    return cdf


def bootstrap_upper(d: Sequence[int], rng: random.Random, resamples: int = BOOTSTRAP) -> float:
    """The one-sided percentile-bootstrap upper bound of mean(d) at LEVEL. A resample of n
    studies with replacement picks K ~ Binomial(n, share of nonzero d) nonzero studies, each
    uniformly among them: the same distribution as resampling all n, at the cost of K."""
    n = len(d)
    nonzero = [v for v in d if v != 0]
    if not nonzero:
        return 0.0
    cdf = _binomial_cdf(n, len(nonzero) / n)
    means = []
    for _ in range(resamples):
        k = min(bisect.bisect_left(cdf, rng.random()), n)
        means.append(sum(rng.choice(nonzero) for _ in range(k)) / n)
    means.sort()
    return means[min(math.ceil(LEVEL * resamples) - 1, resamples - 1)]


def gate(d: Sequence[int], rng: random.Random) -> Gate:
    """Cut 2's screen on the first SCREEN_SIZE studies of the draw, then criterion 1's bound."""
    screen = d[:SCREEN_SIZE]
    if sum(screen) / len(screen) >= 0:
        return Gate(screened_out=True, upper=None)
    return Gate(screened_out=False, upper=bootstrap_upper(d, rng))


def accepted(result: Gate, margin: float) -> bool:
    return result.upper is not None and result.upper < -margin


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def curve(edits: Sequence[Sequence[int]], draws: int, rng: random.Random) -> dict[str, Any]:
    """The gate on `draws` VAL draws per edit; the false-accept rate at every margin."""
    results: list[Gate] = []
    n = len(edits[0])
    if n < VAL_SIZE:
        raise Refused(f"the sample has {n} studies, fewer than a VAL draw of {VAL_SIZE}")
    for d in edits:
        for _ in range(draws):
            idx = rng.sample(range(n), VAL_SIZE)
            results.append(gate([d[i] for i in idx], rng))
    total = len(results)
    rates = {}
    for m in MARGINS:
        hits = sum(accepted(r, m) for r in results)
        low, high = wilson(hits, total)
        rates[f"{m:.2f}"] = {"accepted": hits, "rate": hits / total, "wilson_95": [low, high]}
    chosen = next((m for m in MARGINS if rates[f"{m:.2f}"]["rate"] <= TARGET), None)
    return {
        "gate_evaluations": total,
        "screened_out": sum(r.screened_out for r in results),
        "rates": rates,
        "margin": chosen,
        "testable": chosen is not None and chosen <= NOT_TESTABLE_ABOVE,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="P2 gate noise under null edits.")
    parser.add_argument("--sample", type=Path, required=True, help="the P2 draw's manifest")
    parser.add_argument("--incumbent", type=Path, required=True, help="its seed-v1 score dir")
    parser.add_argument("--edit", type=Path, action="append", required=True, help="a score dir")
    parser.add_argument("--draws", type=int, default=1000, help="VAL draws per null edit")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        studies = [row.study_hash for row in read_manifest(args.sample)]
        incumbent = read_errors(args.incumbent)
        edits = [differences(studies, incumbent, read_errors(e)) for e in args.edit]
        result = curve(edits, args.draws, random.Random(SEED))
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (DataFileError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read ({type(error).__name__})", file=sys.stderr)
        return 1
    summary = {
        "studies": len(studies),
        "null_edits": len(edits),
        "changed_studies": [sum(v != 0 for v in d) for d in edits],
        "mean_d": [sum(d) / len(d) for d in edits],
        "draws_per_edit": args.draws,
        "val_size": VAL_SIZE,
        "screen_size": SCREEN_SIZE,
        "bootstrap": BOOTSTRAP,
        "target": TARGET,
        "not_testable_above": NOT_TESTABLE_ABOVE,
        **result,
    }
    print(json.dumps(summary, indent=2) if args.json else _text(summary))
    return 0


def _text(s: dict[str, Any]) -> str:
    lines = [
        f"P2 gate noise: {s['null_edits']} null edits, {s['studies']} studies, "
        f"{s['draws_per_edit']} VAL draws of {s['val_size']} each (screen {s['screen_size']}, "
        f"bootstrap {s['bootstrap']})",
        "studies whose errors the edit changed: " + ", ".join(map(str, s["changed_studies"])),
        "mean d per edit: " + ", ".join(f"{v:+.4f}" for v in s["mean_d"]),
        f"gate evaluations {s['gate_evaluations']}, screened out {s['screened_out']}",
        "",
        "margin  accepted  rate    Wilson 95%",
    ]
    for m, r in s["rates"].items():
        low, high = r["wilson_95"]
        lines.append(f"{m:>6}  {r['accepted']:>8}  {r['rate']:.4f}  {low:.4f}-{high:.4f}")
    margin = "none in the grid" if s["margin"] is None else f"{s['margin']:.2f}"
    verdict = "testable" if s["testable"] else "NOT testable"
    lines += [
        "",
        f"smallest margin with a rate <= {s['target']:.2f}: {margin}; RQ1 {verdict} "
        f"(not testable above {s['not_testable_above']:.2f} errors per study)",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
