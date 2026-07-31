"""Dev entrypoint: serves the FastAPI app + static frontend on http://localhost:8000.

Run locally:
    python3 -m backend.run          # or: uvicorn backend.app:app --reload
In Docker:
    uvicorn backend.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import os

import uvicorn
from fastapi.staticfiles import StaticFiles

from backend.app import app

_FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
if os.path.isdir(_FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    uvicorn.run("backend.run:app", host="0.0.0.0", port=8000, reload=True)
