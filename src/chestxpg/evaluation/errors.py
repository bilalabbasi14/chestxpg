"""Errors of the evaluation module (decision 0015)."""


class EvaluationError(ValueError):
    """Unusable evaluator tables, model output, checkpoint or input file. Messages name
    labels, entity IDs, files, lines and checkpoint sources; never report text, study IDs or
    paths."""


class AdapterUnavailable(RuntimeError):
    """A model adapter cannot load its model: the dependencies it needs are not installed."""
