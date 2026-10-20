"""The built reviewer frontend, served by the API server in production mode (decision 0013,
design §5.3): files of the build folder as they are, and index.html for every other app
route (the single-page app routes in the browser). GET only, like the API.

No request path ever reaches outside the build folder: a path with a parent segment, a
backslash, a drive colon or NUL is refused, and a resolved file must still lie inside the
folder. Paths under api/ are never answered with the app, so /api/v1 behaves as before.
"""

from pathlib import Path, PurePosixPath

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

INDEX_FILE = "index.html"
_REFUSED = ("\\", ":", "\x00")


def is_build(folder: Path) -> bool:
    return (folder / INDEX_FILE).is_file()


def frontend_router(folder: Path) -> APIRouter:
    root = folder.resolve()
    index = root / INDEX_FILE
    router = APIRouter(include_in_schema=False)

    @router.get("/{path:path}")
    def frontend(path: str) -> FileResponse:
        parts = PurePosixPath(path).parts
        if (
            any(ch in path for ch in _REFUSED)
            or ".." in parts
            or path.startswith("/")
            or (parts[:1] == ("api",))
        ):
            raise HTTPException(status_code=404, detail="not found")
        candidate = (root / path).resolve()
        if not candidate.is_relative_to(root):
            raise HTTPException(status_code=404, detail="not found")
        if candidate.is_file():
            return FileResponse(candidate)
        # A missing file (anything with an extension) is 404; an app route gets the app.
        if PurePosixPath(path).suffix:
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(index)

    return router
