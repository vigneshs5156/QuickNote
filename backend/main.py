"""QuickNote — supermarket billing API (FastAPI).

Serves the JSON API under /api and, when the frontend has been built, the web app itself.
"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables before anything reads them (database URL, API keys).
load_dotenv(Path(__file__).parent / ".env")
load_dotenv()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from sqlalchemy import text  # noqa: E402

from database import DATABASE_URL, SessionLocal  # noqa: E402
from routers import admin, auth, catalog, sales, subscription  # noqa: E402
from services.setup import init_db  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    logger.info("Database ready (%s)", "PostgreSQL" if DATABASE_URL.startswith("postgresql") else "SQLite")
    yield


app = FastAPI(title="QuickNote API", description="Supermarket billing", version="3.0.0", lifespan=lifespan)

# Only needed when the frontend is served from a different origin (e.g. the Vite dev server).
origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return response


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health_check():
    """For load balancers and uptime checks: also confirms the database answers."""
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(sales.router)
app.include_router(subscription.router)
app.include_router(admin.router)


# ── Web app ─────────────────────────────────────────────────────────────────

FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parent.parent / "frontend" / "dist")).resolve()

if FRONTEND_DIST.is_dir():
    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web_app(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST):
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
