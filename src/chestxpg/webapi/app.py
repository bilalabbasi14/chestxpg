"""The reviewer API application (decision 0013): read-only JSON under /api/v1, CORS only for
the configured frontend origins, and optionally the built frontend on the same server."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from chestxpg.webapi import graphs, live, runs
from chestxpg.webapi.frontend import frontend_router
from chestxpg.webapi.models import API_PREFIX, DISCLAIMER
from chestxpg.webapi.settings import Resources, Settings, app_version

TITLE = "ChestXPG reviewer API"
_log = logging.getLogger(__name__)


def _load_model_backends(settings: Settings) -> object | None:
    """Load real model backends if config is provided. Returns a ``ModelBackends``
    instance or ``None``. Imports are deferred so the ``models`` extra is only needed
    when a model config is actually given."""
    if settings.model_config_path is None:
        return None
    from chestxpg.models.build import build_backends
    from chestxpg.models.config import BackendsConfig
    from chestxpg.models.images import ImageStore
    from chestxpg.models.templates import load_template_set

    _log.info("Loading model backends from %s …", settings.model_config_path)
    config = BackendsConfig.from_file(settings.model_config_path)
    templates = (
        load_template_set(settings.template_set_path) if settings.template_set_path else None
    )
    if templates is None:
        raise RuntimeError("--template-set is required with --model-config")
    images = ImageStore.from_directory(settings.images_dir) if settings.images_dir else None
    if images is None:
        raise RuntimeError("--images-dir is required with --model-config")
    vocabulary = Resources(settings).vocabulary
    model_backends = build_backends(config, templates, images, vocabulary)
    _log.info("Model backends loaded: VLM=%s", config.vlm.model_id)
    return model_backends


def create_app(settings: Settings | None = None) -> FastAPI:
    """The app over `settings`. Data files are read on first use, never written."""
    settings = settings or Settings()
    app = FastAPI(
        title=TITLE,
        version=app_version(),
        description=f"{DISCLAIMER} Read-only access to graphs and run logs.",
    )
    app.state.settings = settings
    app.state.resources = Resources(settings)
    app.state.model_backends = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET"],
        allow_headers=[],
    )
    app.include_router(graphs.router, prefix=API_PREFIX)
    app.include_router(runs.router, prefix=API_PREFIX)
    if settings.live_mode:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Content-Type"],
        )
        app.state.model_backends = _load_model_backends(settings)
        app.include_router(live.router, prefix=API_PREFIX)
    if settings.frontend_dir is not None:
        # last, so every API route matches first
        app.include_router(frontend_router(settings.frontend_dir))
    return app
