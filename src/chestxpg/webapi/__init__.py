"""Read-only backend API for the reviewer web app (spec §14 M11; decision 0013).

A thin layer over the pipeline's own loaders: the graph registry, `validate`, the template
manifest, the viz diff, `load_run`, the measures and step replay. No write endpoints; no
request ever names a file.
"""

from chestxpg.webapi.app import create_app
from chestxpg.webapi.settings import Settings

__all__ = ["Settings", "create_app"]
