"""Settings of the reviewer API and the data it reads (decision 0013). Paths are fixed at
start-up; no request ever names a file."""

import importlib.metadata
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from chestxpg.executor.runners import DEFAULT_CLASSIFIER_TABLE, load_classifier_table
from chestxpg.graph.registry import DEFAULT_REGISTRY_DIR, GraphRegistry
from chestxpg.validation import DEFAULT_TEMPLATE_MANIFEST, load_template_ids
from chestxpg.vocab import Vocabulary, load_vocabulary

DEFAULT_VOCABULARY = Path("docs") / "spec" / "vocab_v1.0.yaml"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
# The frontend dev server (Vite's default port); the only CORS origin unless configured.
DEFAULT_CORS_ORIGINS = ("http://localhost:5173",)
LOCALHOST_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})
# Seconds a scripted live run pauses after each step, so a viewer can follow the path.
DEFAULT_LIVE_STEP_DELAY_S = 1.0


def app_version() -> str:
    try:
        return importlib.metadata.version("chestxpg")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


class Settings(BaseModel):
    """Where the API reads from, and how it is served. Relative paths resolve against the
    working directory."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    runs_dir: Path = Path("runs")
    graphs_dir: Path = DEFAULT_REGISTRY_DIR
    vocabulary_path: Path = DEFAULT_VOCABULARY
    template_manifest_path: Path = DEFAULT_TEMPLATE_MANIFEST
    # SECOND_READ target concepts are checked against it (B9; decision 0019)
    classifier_table_path: Path = DEFAULT_CLASSIFIER_TABLE
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    code_version: str | None = None  # the CLI passes `git describe`; None shows "unknown"
    # A built frontend (webapp/dist) to serve next to the API; None: the API only.
    frontend_dir: Path | None = None
    live_mode: bool = False  # Phase 4: enable /api/v1/live/* endpoints
    # Pause after each step of a scripted live run (display pacing only: the run's records
    # are the same). A real-model run is not slowed.
    live_step_delay_s: float = Field(default=DEFAULT_LIVE_STEP_DELAY_S, ge=0)
    # Real-model live inference: when all three are set, the live endpoints use a real VLM
    # instead of scripted backends. Requires torch, the model weights, and a GPU.
    model_config_path: Path | None = None
    template_set_path: Path | None = None
    images_dir: Path | None = None

    @property
    def is_localhost(self) -> bool:
        return self.host in LOCALHOST_NAMES


class Resources:
    """The data files behind the settings, each read on first use, so the app (and its
    OpenAPI schema) can be built without any of them."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def registry(self) -> GraphRegistry:
        return GraphRegistry(self.settings.graphs_dir)

    @cached_property
    def vocabulary(self) -> Vocabulary:
        return load_vocabulary(self.settings.vocabulary_path)

    @cached_property
    def template_ids(self) -> frozenset[str]:
        return load_template_ids(self.settings.template_manifest_path)

    @cached_property
    def classifier_concepts(self) -> frozenset[str]:
        """The concepts the classifier label table maps to (B9's SECOND_READ check)."""
        table = load_classifier_table(self.settings.classifier_table_path, self.vocabulary)
        return frozenset(row.concept for row in table.values())
