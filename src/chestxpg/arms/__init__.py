"""Graph-less arms (spec v0.7 §9.1; decision 0016): arm A, the single pass, with its minimal run
logs. Arm B (the no-graph agent, M4) comes later."""

from chestxpg.arms.single_pass import (
    ARM_A_TEMPLATE_ID,
    SINGLE_PASS_FILES,
    SinglePassCallRecord,
    SinglePassManifest,
    SinglePassRun,
    SinglePassStudy,
    SinglePassStudyRecord,
    SinglePassTracer,
    is_single_pass_run,
    load_single_pass_run,
    run_single_pass,
)

__all__ = [
    "ARM_A_TEMPLATE_ID",
    "SINGLE_PASS_FILES",
    "SinglePassCallRecord",
    "SinglePassManifest",
    "SinglePassRun",
    "SinglePassStudy",
    "SinglePassStudyRecord",
    "SinglePassTracer",
    "is_single_pass_run",
    "load_single_pass_run",
    "run_single_pass",
]
