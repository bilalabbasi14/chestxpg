"""Errors of the model backends (decision 0016)."""


class ModelConfigError(ValueError):
    """An unusable model configuration, image folder or option. Messages name fields and
    options, never paths."""


class TemplateError(ValueError):
    """An unusable template set, or a template ID or field it does not cover."""


class BackendUnavailable(RuntimeError):
    """A real model cannot load as pinned: the `models` extra is not installed in this
    environment, or it loads another image processor than the pinned one."""
