"""Run one arm on TEST, once, after the pre-registration is signed (spec v0.8 §6.1 R-1a to R-1c,
§6.2; pre-registration A-0 v1.0 §5; decision 0025).

    UV_PROJECT_ENVIRONMENT=.venv-models uv run python scripts/run_test.py \\
        --manifest-dir <dir> --jpg-dir <dir> --config <models.yaml> --out <dir> \\
        --arm D|B|A --preregistration <commit> [--resume <an interrupted run directory>]

It refuses to start unless:
- `--preregistration` names a commit that is an ancestor of the checked-out code and whose
  pre-registration file has every signature row signed and dated;
- the working tree is clean (the run's code version is a commit, not `-dirty`);
- the seed graph is frozen in the registry, and the template sets are the frozen ones
  (config/templates/frozen.yaml; arm B's frozen_arm_b.yaml), with their pinned hashes;
- the run's configuration matches config/test_setup.yaml at every value it lists (models and
  revisions, dtype, image processor, packages, GPU, classifier weights, quality-flag mode, OTHER
  placeholder words): the computing setup frozen from the first TEST run to the last (R-1b);
- --out holds no earlier TEST run of the arm (one run per arm, R-1c), unless --resume.

It runs every study of `manifest_test.csv` in manifest order, with no --limit, --offset,
sample, edit or template option. Quality flags are advisory and the call caps are the frozen
ones (D 29, B 11), as pre-registered.

--resume <run>: after a crash or power loss, runs the studies the interrupted run of the same
arm has not completed, with the same setup, into `<run>-cont<N>`; its manifest names the run it
continues. Not a rerun: completed studies are never repeated (pre-registration §5 item 3).

Data and output rules are those of scripts/run_pilot.py: paths from arguments or environment
variables, keyed study hashes checked before any image is read, logs outside the repository,
counts and timings only on screen.
"""

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from chestxpg.arms import AGENT_FILES, SINGLE_PASS_FILES
from chestxpg.data import DataFileError, load_hash_key
from chestxpg.data.hashing import HASH_KEY_FILE, file_sha256
from chestxpg.enums import Split
from chestxpg.graph.registry import GraphRegistry, GraphStatus
from chestxpg.models import BackendsConfig, BackendUnavailable, ModelConfigError, TemplateError
from chestxpg.tracing.writers import RECORD_FILES
from chestxpg.vocab import load_vocabulary

REPO_ROOT = Path(__file__).resolve().parent.parent
PREREGISTRATION_FILE = "docs/preregistration/preregistration_a0_v1.0.md"
TEST_SETUP = REPO_ROOT / "config" / "test_setup.yaml"
ARMS = ("D", "B", "A")
SIGNATURE_HEADING = "**Signatures**"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _load_pilot() -> Any:
    """scripts/run_pilot.py, whose data checks, seed, template pins and arm runner TEST shares."""
    spec = importlib.util.spec_from_file_location(
        "run_pilot", Path(__file__).resolve().parent / "run_pilot.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


PILOT = _load_pilot()
Refused = PILOT.Refused


# ---------------------------------------------------------------------------
# the signed pre-registration
# ---------------------------------------------------------------------------


def signature_rows(text: str) -> list[tuple[str, str, str]]:
    """The rows (name, signature, date) of the table under the signatures heading."""
    lines = text.splitlines()
    try:
        start = next(
            i for i, line in enumerate(lines) if line.strip().startswith(SIGNATURE_HEADING)
        )
    except StopIteration:
        return []
    rows: list[tuple[str, str, str]] = []
    in_table = False
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            if in_table:
                break
            continue
        in_table = True
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 3 or set(cells[0]) <= {"-", ":"} or cells[0] == "Researcher":
            continue
        rows.append((cells[0], cells[1], cells[2]))
    return rows


def check_signed(text: str) -> None:
    """Every signature row has a signature and an ISO date, and there are at least two."""
    rows = signature_rows(text)
    if len(rows) < 2:
        raise Refused("the pre-registration has no signature table with two researchers")
    unsigned = [name for name, signed, date in rows if not signed or not DATE.fullmatch(date)]
    if unsigned:
        raise Refused(
            "the pre-registration is not signed and dated by: " + ", ".join(sorted(unsigned))
        )


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )


def _preregistration_at(commit: str) -> str:
    """The pre-registration file at `commit`, which must be an ancestor of the checked-out code."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise Refused("--preregistration: give a commit hash")
    if _git("cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        raise Refused("--preregistration: no such commit")
    if _git("merge-base", "--is-ancestor", commit, "HEAD").returncode != 0:
        raise Refused("--preregistration: the signed commit is not part of the checked-out code")
    shown = _git("show", f"{commit}:{PREREGISTRATION_FILE}")
    if shown.returncode != 0:
        raise Refused("--preregistration: that commit has no pre-registration file")
    return shown.stdout


# Replaced in tests.
PREREGISTRATION_AT: Callable[[str], str] = _preregistration_at
CODE_VERSION: Callable[[], str] = PILOT.git_code_version


# ---------------------------------------------------------------------------
# the frozen setup
# ---------------------------------------------------------------------------


def setup_differences(config: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """The dotted names of every value in `expected` that `config` lacks or holds differently;
    under `models`, also a role present in one and not the other."""
    differ: list[str] = []

    def walk(want: Any, have: Any, name: str) -> None:
        if isinstance(want, dict) and not (name.endswith("image_processor") or name == "cuda"):
            if not isinstance(have, dict):
                differ.append(name)
                return
            for key, value in want.items():
                walk(value, have.get(key), f"{name}.{key}" if name else key)
            return
        if want != have:
            differ.append(name)

    walk(expected, config, "")
    roles_wanted = set((expected.get("models") or {}).keys())
    roles_have = set((config.get("models") or {}).keys())
    differ.extend(f"models.{role}" for role in sorted(roles_wanted ^ roles_have))
    return sorted(set(differ))


def _expected_setup() -> dict[str, Any]:
    data = yaml.safe_load(TEST_SETUP.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise Refused("config/test_setup.yaml is not a mapping")
    return data


# ---------------------------------------------------------------------------
# runs already made
# ---------------------------------------------------------------------------


def _study_file(arm: str) -> str:
    if arm == "D":
        return RECORD_FILES["study"]
    if arm == "B":
        return AGENT_FILES["study"]
    return SINGLE_PASS_FILES["study"]


def completed_studies(run_dir: Path, arm: str) -> set[str]:
    """The study hashes an (interrupted) run of `arm` completed: every whole record of its
    per-study file; a last line cut off by the interruption is ignored."""
    path = run_dir / _study_file(arm)
    if not path.is_file():
        return set()
    lines = path.read_text(encoding="utf-8").splitlines()
    done: set[str] = set()
    for number, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            if number == len(lines):
                break
            raise Refused(f"--resume: line {number} of the study log is damaged") from None
        done.add(str(record["study_hash"]))
    return done


def _earlier_runs(out: Path, arm: str) -> list[Path]:
    prefix = f"{Split.TEST.value.lower()}-{arm}-"
    if not out.is_dir():
        return []
    return sorted(p for p in out.iterdir() if p.is_dir() and p.name.startswith(prefix))


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run one arm on TEST, once.")
    parser.add_argument("--manifest-dir", type=Path, help="holds the split manifests")
    parser.add_argument("--jpg-dir", type=Path, help="MIMIC-CXR-JPG, the images' root")
    parser.add_argument("--config", type=Path, required=True, help="the models configuration")
    parser.add_argument("--out", type=Path, required=True, help="where the run logs go")
    parser.add_argument("--arm", required=True, choices=ARMS, help="D, B or A")
    parser.add_argument(
        "--preregistration", required=True, help="the commit of the signed pre-registration"
    )
    parser.add_argument("--resume", type=Path, help="an interrupted TEST run of the same arm")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _main(args)
    except Refused as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (DataFileError, ModelConfigError, TemplateError, BackendUnavailable) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _main(args: argparse.Namespace) -> int:
    out = args.out.resolve()
    if out.is_relative_to(REPO_ROOT.resolve()):
        raise Refused("--out is inside the repository: give a directory outside it")
    check_signed(PREREGISTRATION_AT(args.preregistration))
    code_version = CODE_VERSION()
    if code_version == "unknown" or code_version.endswith("-dirty"):
        raise Refused("the working tree is not a clean commit: commit or stash every change")

    earlier = _earlier_runs(out, args.arm)
    done: set[str] = set()
    continues: str | None = None
    if args.resume is None:
        if earlier:
            raise Refused(
                f"--out already holds a TEST run of arm {args.arm}: TEST runs once per arm "
                "(R-1c); give --resume to finish an interrupted run"
            )
    else:
        resume = args.resume.resolve()
        if resume.parent != out or resume not in [p.resolve() for p in earlier]:
            raise Refused(f"--resume: not a TEST run of arm {args.arm} in --out")
        continues = resume.name
        for run in earlier:
            if run.name == continues or run.name.startswith(f"{continues}-cont"):
                done |= completed_studies(run, args.arm)

    manifest_dir = PILOT._directory(
        args.manifest_dir, "--manifest-dir", PILOT.MANIFEST_DIR_VARIABLE
    )
    jpg_dir = PILOT._directory(args.jpg_dir, "--jpg-dir", PILOT.JPG_DIR_VARIABLE)
    hash_key = load_hash_key(PILOT.os.environ, REPO_ROOT / HASH_KEY_FILE)
    manifest_path, rows = PILOT._manifest(manifest_dir, Split.TEST, hash_key)
    if done - {row.study_hash for row in rows}:
        raise Refused("--resume: the interrupted run holds a study that is not in the manifest")
    selected = [row for row in rows if row.study_hash not in done]
    if not selected:
        raise Refused("--resume: every study is already complete")

    vocabulary = load_vocabulary(PILOT.DEFAULT_VOCABULARY)
    registry = GraphRegistry(PILOT.REGISTRY_DIR)
    if registry.entry(PILOT.SEED_GRAPH_ID).status is not GraphStatus.FROZEN:
        raise Refused(f"the seed graph {PILOT.SEED_GRAPH_ID} is not frozen (spec v0.8 §6.2 step 1)")
    graph = PILOT._seed(None, vocabulary)
    templates, frozen = PILOT._templates(None)
    if not frozen:
        raise Refused("the template set is not the frozen one")
    images = PILOT._images(jpg_dir, selected, rows)
    refs = [file_sha256(jpg_dir / row.image_path) for row in selected]
    backends = PILOT.BACKEND_FACTORY(
        BackendsConfig.from_file(args.config), templates, images, vocabulary
    )

    run_config: dict[str, Any] = {
        PILOT.BACKEND_KIND: backends.backend_kind,
        **backends.manifest_config(),
        "max_calls": graph.budget.max_calls,
        PILOT.QUALITY_FLAGS: PILOT.QualityFlagUse.ADVISORY.value,
        PILOT.OTHER_PLACEHOLDERS_KEY: sorted(PILOT.load_other_placeholders(PILOT.OTHER_TEXT)),
        PILOT.FROZEN_TEMPLATES_KEY: frozen,
        "preregistration": args.preregistration,
        "continues": continues,
        "data": {
            "manifest": manifest_path.name,
            "manifest_sha256": file_sha256(manifest_path),
            "studies": len(selected),
            "study_hash": PILOT.HASH_SCHEME,
        },
    }
    differ = setup_differences(run_config, _expected_setup())
    if differ:
        raise Refused("the setup differs from the frozen TEST setup (R-1b): " + ", ".join(differ))

    run_id = None
    if continues is not None:
        parts = sum(run.name.startswith(f"{continues}-cont") for run in earlier)
        run_id = f"{continues}-cont{parts + 1}"
    PILOT.run_arm(
        args.arm,
        out,
        Split.TEST,
        graph,
        vocabulary,
        backends,
        list(zip(selected, refs, strict=True)),
        run_config,
        code_version,
        run_id=run_id,
    )
    peak = backends.peak_gpu_memory_bytes()
    print(f"peak GPU memory: {f'{peak / 2**30:.2f} GiB' if peak else 'not available'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
