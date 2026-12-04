"""The reviewer API application (decision 0013): read-only JSON under /api/v1, CORS only for
the configured frontend origins, and optionally the built frontend on the same server."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from chestxpg.webapi import graphs, live, runs
from chestxpg.webapi.frontend import frontend_router
from chestxpg.webapi.models import API_PREFIX, DISCLAIMER
from chestxpg.webapi.settings import Resources, Settings, app_version

TITLE = "ChestXPG reviewer API"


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
        app.include_router(live.router, prefix=API_PREFIX)
    if settings.frontend_dir is not None:
        # last, so every API route matches first
        app.include_router(frontend_router(settings.frontend_dir))
    return app
