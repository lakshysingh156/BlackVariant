"""Optional same-origin serving of the built web console from the API process.

Local Compose and the production Compose stack serve the console through Caddy.
PaaS targets that run a single container (such as Render) build the web bundle
into the API image and set ``BV_WEB_DIR``. API routes stay registered first; a
catch-all serves files from a startup-built static index and falls back to
``index.html`` for client-side routes.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

_API_NAMESPACES = ("v1",)
_API_EXACT_PATHS = {"healthz", "readyz"}
_IMMUTABLE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}
_NO_CACHE_HEADERS = {"Cache-Control": "no-cache"}


def _build_static_index(root: Path) -> dict[str, Path]:
    """Map bundle-relative POSIX paths to files contained inside ``root``."""
    static_files: dict[str, Path] = {}
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        resolved = path.resolve()
        try:
            relative = resolved.relative_to(root)
        except ValueError:
            continue
        static_files[relative.as_posix()] = resolved
    return static_files


def _is_safe_request_path(full_path: str) -> bool:
    if full_path.startswith("/") or "\\" in full_path or "\x00" in full_path:
        return False
    return all(part not in {".", ".."} for part in full_path.split("/"))


def register_web_console(app: FastAPI, web_dir: str | Path) -> None:
    root = Path(web_dir).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"BV_WEB_DIR must contain index.html: {root}")
    static_files = _build_static_index(root)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_console(full_path: str) -> FileResponse:
        if full_path in _API_EXACT_PATHS or any(
            full_path == prefix or full_path.startswith(f"{prefix}/") for prefix in _API_NAMESPACES
        ):
            raise HTTPException(status_code=404)
        if not _is_safe_request_path(full_path):
            raise HTTPException(status_code=404)

        static_file = static_files.get(full_path)
        if static_file is not None:
            headers = _IMMUTABLE_HEADERS if full_path.startswith("assets/") else _NO_CACHE_HEADERS
            return FileResponse(static_file, headers=headers)

        if full_path.startswith("assets/") or "." in Path(full_path).name:
            raise HTTPException(status_code=404)

        return FileResponse(index, media_type="text/html", headers=_NO_CACHE_HEADERS)
