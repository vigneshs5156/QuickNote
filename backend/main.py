"""QuickNote — supermarket billing API (FastAPI).

Serves the JSON API under /api and, when the frontend has been built, the web app itself.
"""

import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables before anything reads them (database URL, API keys).
load_dotenv(Path(__file__).parent / ".env")
load_dotenv()

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from sqlalchemy import text  # noqa: E402

from database import DATABASE_URL, SessionLocal  # noqa: E402
from models import ServiceInfo  # noqa: E402
from routers import admin, auth, catalog, data, orders, sales, shifts, subscription  # noqa: E402
from services.setup import init_db  # noqa: E402
from services.mailer import validate_mail_config  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
logger = logging.getLogger(__name__)
access_log = logging.getLogger("quicknote.access")

# Error tracking: set SENTRY_DSN to send unexpected errors (with the request id) to Sentry. Needs sentry-sdk.
if os.getenv("SENTRY_DSN"):
    try:
        import sentry_sdk

        sentry_sdk.init(dsn=os.getenv("SENTRY_DSN"), environment=os.getenv("APP_ENV", "production"),
                        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0")), send_default_pii=False)
        logger.info("Sentry error tracking on")
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed: pip install sentry-sdk")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_mail_config()
    init_db()
    logger.info("Database ready (%s)", "PostgreSQL" if DATABASE_URL.startswith("postgresql") else "SQLite")
    yield


app = FastAPI(title="QuickNote API", description="Supermarket billing", version="3.0.0", lifespan=lifespan)

# Only needed when the frontend is served from a different origin (e.g. the Vite dev server).
origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])


# Only the app's own files, plus Razorpay's checkout window for paying for a plan.
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self' https://checkout.razorpay.com",
    "style-src 'self' 'unsafe-inline'",  # React style attributes (chart bars, product tints)
    "img-src 'self' data: blob: https://*.razorpay.com",
    "font-src 'self'",
    "connect-src 'self' https://*.razorpay.com",
    "frame-src https://api.razorpay.com https://checkout.razorpay.com",
    "media-src 'self' blob:",
    "worker-src 'self'",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'self'",
])


@app.middleware("http")
async def security_headers(request, call_next):
    """Security headers, a request id on every response, and one log line per API request with its timing."""
    request_id = request.headers.get("x-request-id", "")[:64] or secrets.token_hex(8)
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self), geolocation=(), payment=(self)")
    if request.url.scheme == "https":  # behind the TLS proxy (uvicorn --proxy-headers)
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if response.headers.get("content-type", "").startswith("text/html") and os.getenv("CSP", "on").lower() != "off":
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        access_log.info("%s %s %d %.0fms id=%s", request.method, request.url.path, response.status_code,
                        (time.perf_counter() - started) * 1000, request_id)
    return response


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    """Log the traceback with the request id, and give the user the id to quote to support."""
    request_id = getattr(request.state, "request_id", "")
    logger.exception("Unhandled error on %s %s (request id %s)", request.method, request.url.path, request_id)
    return JSONResponse(status_code=500, headers={"X-Request-ID": request_id},
                        content={"detail": f"Something went wrong on our side. If it keeps happening, tell support this code: {request_id}"})


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health_check():
    """For load balancers and uptime checks: also confirms the database answers."""
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ok"}


@app.get("/api/service", response_model=ServiceInfo)
def service_info():
    """Who runs this installation, for the legal pages and "contact support" links. No sign-in needed."""
    return ServiceInfo(
        company_name=os.getenv("COMPANY_NAME", "QuickNote"),
        support_email=os.getenv("SUPPORT_EMAIL", ""),
        support_phone=os.getenv("SUPPORT_PHONE", ""),
        address=os.getenv("COMPANY_ADDRESS", ""),
        jurisdiction=os.getenv("LEGAL_JURISDICTION", "India"),
    )


app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(sales.router)
app.include_router(subscription.router)
app.include_router(admin.router)
app.include_router(data.router)
app.include_router(shifts.router)
app.include_router(orders.router)


# ── Web app ─────────────────────────────────────────────────────────────────

FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parent.parent / "frontend" / "dist")).resolve()

if FRONTEND_DIST.is_dir():
    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web_app(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST):
            if path.startswith("assets/"):  # content-hashed names: safe to keep for good
                return FileResponse(candidate, headers={"Cache-Control": "public, max-age=31536000, immutable"})
            if path in ("sw.js", "manifest.webmanifest"):  # must update with each release
                return FileResponse(candidate, headers={"Cache-Control": "no-cache"},
                                    media_type="application/manifest+json" if path.endswith(".webmanifest") else None)
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
