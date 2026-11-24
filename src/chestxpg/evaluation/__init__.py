"""Evaluators (spec v0.7 §7.5, §8.3, §10.1-10.3, §11.6 item 10, §12.1; decision 0015).

One Evaluator protocol over generated and reference Findings text, per study: the CheXbert
gate counts, RadGraph F1 and GREEN significant-error counts; CheXbert strata for the M0
pipeline; checkpoint pins; stub models; and the model adapters, whose dependencies (the
`evaluators` extra) are imported only when a real model is loaded.
"""

from chestxpg.evaluation.adapters import (
    GREEN_AUTHORS_BATCH_SIZE,
    load_chexbert_model,
    load_green_model,
    load_radgraph_model,
)
from chestxpg.evaluation.checkpoints import (
    BERT_BASE_UNCASED_SOURCE,
    CHEXBERT_SOURCE,
    GREEN_SOURCE,
    PUBMEDBERT_SOURCE,
    RADGRAPH_SOURCE,
    CheckpointPin,
    CheckpointSource,
    checkpoint_sha256,
    verify_checkpoint,
)
from chestxpg.evaluation.chexbert import (
    CheXbertEvaluator,
    CheXbertHead,
    CheXbertHeads,
    CheXbertLabeler,
    CheXbertModel,
)
from chestxpg.evaluation.errors import AdapterUnavailable, EvaluationError
from chestxpg.evaluation.gate import (
    GateErrorKind,
    GateMeasure,
    GateScore,
    LabelOutcome,
    PairedVector,
    paired_vector,
    score_gate,
)
from chestxpg.evaluation.green import (
    GreenCategories,
    GreenEvaluator,
    GreenModel,
    GreenParse,
    parse_green_output,
)
from chestxpg.evaluation.labels import GATE_RULE, LabelTables, LabelValue
from chestxpg.evaluation.protocol import (
    Evaluator,
    EvaluatorInfo,
    ModelDescription,
    ReportPair,
    StudyScore,
)
from chestxpg.evaluation.radgraph import (
    Annotation,
    Entity,
    RadGraphEvaluator,
    RadGraphF1,
    RadGraphModel,
    Relation,
    parse_annotation,
    radgraph_f1,
    set_f1,
)
from chestxpg.evaluation.strata import CheXbertStrata, chexbert_strata
from chestxpg.evaluation.stubs import StubCheXbertModel, StubGreenModel, StubRadGraphModel

__all__ = [
    "BERT_BASE_UNCASED_SOURCE",
    "CHEXBERT_SOURCE",
    "GATE_RULE",
    "GREEN_AUTHORS_BATCH_SIZE",
    "GREEN_SOURCE",
    "PUBMEDBERT_SOURCE",
    "RADGRAPH_SOURCE",
    "AdapterUnavailable",
    "Annotation",
    "CheXbertEvaluator",
    "CheXbertHead",
    "CheXbertHeads",
    "CheXbertLabeler",
    "CheXbertModel",
    "CheXbertStrata",
    "CheckpointPin",
    "CheckpointSource",
    "Entity",
    "EvaluationError",
    "Evaluator",
    "EvaluatorInfo",
    "GateErrorKind",
    "GateMeasure",
    "GateScore",
    "GreenCategories",
    "GreenEvaluator",
    "GreenModel",
    "GreenParse",
    "LabelOutcome",
    "LabelTables",
    "LabelValue",
    "ModelDescription",
    "PairedVector",
    "RadGraphEvaluator",
    "RadGraphF1",
    "RadGraphModel",
    "Relation",
    "ReportPair",
    "StubCheXbertModel",
    "StubGreenModel",
    "StubRadGraphModel",
    "StudyScore",
    "checkpoint_sha256",
    "chexbert_strata",
    "load_chexbert_model",
    "load_green_model",
    "load_radgraph_model",
    "paired_vector",
    "parse_annotation",
    "parse_green_output",
    "radgraph_f1",
    "score_gate",
    "set_f1",
    "verify_checkpoint",
]
