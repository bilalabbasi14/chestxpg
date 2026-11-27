"""The refiner's dry run on PILOT (spec v0.8 §14 M7, §20 #45; decision 0024; decision M7-pass).

    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/refiner_dry_run.py \\
        --config <models.yaml> --run <seed-v1 PILOT run dir> --scores <its score dir> \\
        --out <dir> [--rounds 12] [--templates config/templates/refiner_v1.yaml] [--json]

Σ (the aggregator's text-free statistics) comes from one logged seed-v1 run on PILOT and its
gate-evaluator scores. Each round the refiner proposes one operation set for seed-v1 (the
incumbent stays seed-v1: nothing is gated), which goes through the steps of the loop:
parse (with up to two retries), the never-editable guard, the applier, the guard on the
applied graph, a check that the graph changed at all (`no_change` otherwise) and the
validator (B1-B9, B8 the linter). A set that fails goes to the rejection memory with its
reason; a valid set goes there too, marked "not gated (dry run)", so later
rounds see it and propose something else. The memory shows the last three.

Written to `--out` (outside the repository): `rounds.jsonl` (per round the operations, the
failure codes and the refiner's raw replies), `candidates/<graph_id>.json` for every valid set
(for `run_pilot.py --candidate`), `summary.json`. Printed: counts only. The M7 criterion: at
least half of the rounds give a set that passes every check.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from chestxpg.backends.types import DecodingParams
from chestxpg.enums import Split
from chestxpg.evolution import (
    RESTRICTED,
    OperationError,
    apply_operations,
    changes_nothing,
    guard_graph,
    guard_operations,
    restriction_failures,
)
from chestxpg.evolution.aggregate import AggregateError, aggregate, read_gate_errors
from chestxpg.evolution.library import executable_library
from chestxpg.evolution.refine import Proposal, propose
from chestxpg.executor.runners import DEFAULT_CLASSIFIER_TABLE, load_classifier_table
from chestxpg.graph import Graph
from chestxpg.graph.io import canonical_json
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.models import BackendsConfig, BackendUnavailable, ModelConfigError
from chestxpg.models.config import ModelConfig
from chestxpg.models.engine import Engine
from chestxpg.models.loaders import load_engine
from chestxpg.models.refiner import ModelRefiner
from chestxpg.models.templates import load_template_set
from chestxpg.tracing import RunLogError, load_run
from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST, load_template_ids, validate
from chestxpg.vocab import load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VOCABULARY = REPO_ROOT / "docs" / "spec" / "vocab_v1.0.yaml"
DEFAULT_TEMPLATES = REPO_ROOT / "config" / "templates" / "refiner_v1.yaml"
REGISTRY_DIR = REPO_ROOT / DEFAULT_REGISTRY_DIR
TEMPLATE_MANIFEST = REPO_ROOT / DEFAULT_TEMPLATE_MANIFEST
CLASSIFIER_TABLE = REPO_ROOT / DEFAULT_CLASSIFIER_TABLE
SEED_GRAPH_ID = "seed-v1"
TEMPLATE_ID = "refiner_v1"
ROUNDS = 12  # decision 45-refiner's dry run
MEMORY = 3  # the rejection memory shown (decision 45-refiner)
PASS_SHARE = 0.5  # decision M7-pass
NOT_GATED = "not gated (dry run)"
VALID = "valid"
NO_CHANGE = "no_change"  # the set restates current values: the graph is unchanged

ENGINE_LOADER: Callable[[ModelConfig], Engine] = load_engine


class Refused(Exception):
    pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The refiner's dry run on PILOT (M7).")
    parser.add_argument("--config", type=Path, required=True, help="the model configuration")
    parser.add_argument("--run", type=Path, required=True, help="a seed-v1 PILOT run")
    parser.add_argument("--scores", type=Path, required=True, help="its score directory")
    parser.add_argument("--out", type=Path, required=True, help="a new output directory")
    parser.add_argument("--rounds", type=int, default=ROUNDS, help="refiner rounds")
    parser.add_argument("--templates", type=Path, default=DEFAULT_TEMPLATES)
    parser.add_argument(
        "--restricted", action="store_true", help="apply the V72-5 restriction (decision 0024)"
    )
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    return parser


def _call_ids(round_number: int) -> Callable[[], str]:
    counter = iter(range(1, 1_000))
    return lambda: f"refiner-r{round_number}-a{next(counter)}"


def check_candidate(
    seed: Graph,
    proposal: Proposal,
    graph_id: str,
    *,
    vocabulary: Any,
    template_ids: frozenset[str],
    classifier_concepts: set[str],
    restricted: bool = False,
) -> tuple[str, Graph | None]:
    """The round's outcome: `valid` and the candidate, or the first failing step's code."""
    if proposal.operations is None:
        return "refiner_failed", None
    if restricted:
        outside = restriction_failures(seed, proposal.operations, RESTRICTED)
        if outside:
            return f"restriction:{outside[0].code}", None
    guarded = guard_operations(seed, proposal.operations)
    if guarded:
        return f"guard:{guarded[0].code}", None
    try:
        candidate = apply_operations(seed, proposal.operations, graph_id=graph_id)
    except OperationError as error:
        return f"apply:{error.code}", None
    guarded = guard_graph(seed, candidate)
    if guarded:
        return f"guard:{guarded[0].code}", None
    if changes_nothing(seed, candidate):
        return NO_CHANGE, None
    result = validate(candidate, vocabulary, template_ids, classifier_concepts=classifier_concepts)
    if not result.ok:
        return "invalid:" + ",".join(sorted({f.check.value for f in result.failed})), None
    return VALID, candidate


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = _run(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (AggregateError, RunLogError, ModelConfigError, BackendUnavailable) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:  # its message would hold a path
        print(f"error: a file cannot be read or written ({type(error).__name__})", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2) if args.json else _text(summary))
    return 0


def _run(args: argparse.Namespace) -> dict[str, Any]:
    if args.rounds < 1:
        raise Refused("--rounds must be at least 1")
    if args.out.exists() and any(args.out.iterdir()):
        raise Refused("--out already holds files")
    run = load_run(args.run)
    if run.manifest.graph_id != SEED_GRAPH_ID or run.manifest.split is not Split.PILOT:
        raise Refused(f"--run must be a {SEED_GRAPH_ID} run on PILOT")
    seed = GraphRegistry(REGISTRY_DIR).get(SEED_GRAPH_ID)
    vocabulary = load_vocabulary(DEFAULT_VOCABULARY)
    template_ids = load_template_ids(TEMPLATE_MANIFEST)
    table = load_classifier_table(CLASSIFIER_TABLE, vocabulary)
    classifier_concepts = {row.concept for row in table.values()}
    statistics = aggregate(run, seed, vocabulary, read_gate_errors(args.scores))
    library = executable_library(vocabulary, template_ids, classifier_concepts)
    config = BackendsConfig.from_file(args.config)
    templates = load_template_set(args.templates)
    refiner = ModelRefiner(ENGINE_LOADER(config.refiner_model()), templates)
    graph_json = json.loads(canonical_json(seed))

    (args.out / "candidates").mkdir(parents=True)
    memory: list[dict[str, Any]] = []
    outcomes: list[str] = []
    attempts: list[int] = []
    kinds: Counter[str] = Counter()
    with (args.out / "rounds.jsonl").open("w", encoding="utf-8") as log:
        for number in range(1, args.rounds + 1):
            proposal = propose(
                refiner,
                template_id=TEMPLATE_ID,
                graph=graph_json,
                library=library,
                statistics=statistics.model_dump(mode="json"),
                rejections=memory[-MEMORY:],
                decoding=DecodingParams(temperature=0),
                new_call_id=_call_ids(number),
            )
            graph_id = f"{SEED_GRAPH_ID}-dry{number}"
            outcome, candidate = check_candidate(
                seed, proposal, graph_id,
                vocabulary=vocabulary, template_ids=template_ids,
                classifier_concepts=classifier_concepts, restricted=args.restricted,
            )  # fmt: skip
            outcomes.append(outcome)
            attempts.append(len(proposal.attempts))
            operations = (
                [op.model_dump(mode="json") for op in proposal.operations.operations]
                if proposal.operations is not None
                else None
            )
            if operations is not None:
                kinds.update(op["op"] for op in operations)
                memory.append(
                    {"operations": operations, "reason": NOT_GATED if outcome == VALID else outcome}
                )
            if candidate is not None:
                (args.out / "candidates" / f"{graph_id}.json").write_bytes(
                    canonical_json(candidate)
                )
            log.write(
                json.dumps(
                    {
                        "round": number,
                        "outcome": outcome,
                        "operations": operations,
                        "rationale": proposal.operations.rationale if proposal.operations else None,
                        "attempts": [
                            {
                                "call_id": a.call_id,
                                "failure": a.failure,
                                "raw_output": a.response.raw_output,
                                "tokens_out": a.response.meta.tokens_out,
                            }
                            for a in proposal.attempts
                        ],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    valid = outcomes.count(VALID)
    summary = {
        "rounds": args.rounds,
        "valid": valid,
        "valid_share": valid / args.rounds,
        "m7_pass": valid / args.rounds >= PASS_SHARE,
        "outcomes": dict(Counter(outcomes)),
        "attempts_per_round": dict(Counter(attempts)),
        "operation_kinds": dict(kinds),
        "templates_sha256": templates.sha256,
        "restricted": args.restricted,
        "statistics_studies": statistics.studies,
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def _text(s: dict[str, Any]) -> str:
    outcomes = ", ".join(f"{k} {v}" for k, v in sorted(s["outcomes"].items()))
    kinds = ", ".join(f"{k} {v}" for k, v in sorted(s["operation_kinds"].items())) or "none"
    verdict = "passes" if s["m7_pass"] else "FAILS"
    return "\n".join(
        [
            f"refiner dry run: {s['rounds']} rounds on Σ of {s['statistics_studies']} studies",
            f"valid sets: {s['valid']} ({s['valid_share']:.0%}); M7 criterion (>= 50%) {verdict}",
            f"outcomes: {outcomes}",
            f"operations proposed: {kinds}",
        ]
    )


if __name__ == "__main__":
    sys.exit(main())
