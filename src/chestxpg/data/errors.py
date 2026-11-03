"""Errors of the M0 data pipeline (decision 0014)."""


class DataFileError(ValueError):
    """Input data the pipeline cannot use: a missing or malformed file, a disagreement between
    files, or too few patients. Messages name files, lines and columns, never a cell value, so
    that no ID or report text reaches a terminal or a log."""


class DataIntegrityError(RuntimeError):
    """A pipeline invariant does not hold: the inclusion-flow arithmetic, patient disjointness,
    the source of TEST, or one study per patient. Always a bug, never a data problem."""
