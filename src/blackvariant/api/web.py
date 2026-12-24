"""Optional same-origin serving of the built web console from the API process.

Local Compose and the production Compose stack serve the console through Caddy.
PaaS targets that run a single container (such as Render) build the web bundle
into the API image and set ``BV_WEB_DIR``. API routes stay registered first; a
catch-all serves existing static files and falls back to ``index.html`` for
client-side routes.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

_API_NAMESPACES = ("v1",)
_API_EXACT_PATHS = {"healthz", "readyz"}


def register_web_console(app: FastAPI, web_dir: str | Path) -> None:
    root = Path(web_dir).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"BV_WEB_DIR must contain index.html: {root}")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_console(full_path: str) -> FileResponse:
        if full_path in _API_EXACT_PATHS or any(
            full_path == prefix or full_path.startswith(f"{prefix}/") for prefix in _API_NAMESPACES
        ):
            raise HTTPException(status_code=404)

        candidate = (root / full_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise HTTPException(status_code=404) from exc

        if full_path and candidate.is_file():
            if full_path.startswith("assets/"):
                headers = {"Cache-Control": "public, max-age=31536000, immutable"}
            else:
                headers = {"Cache-Control": "no-cache"}
            return FileResponse(candidate, headers=headers)

        if full_path.startswith("assets/") or "." in Path(full_path).name:
            raise HTTPException(status_code=404)

        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})
