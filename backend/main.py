"""QuickNote Backend — FastAPI application.

Voice-powered food ordering API that transcribes audio via Groq Whisper,
extracts items via Gemini LLM, fuzzy-matches them to the menu, and manages orders.
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware

# Load environment variables from backend/.env or root .env
load_dotenv(Path(__file__).parent / ".env")
load_dotenv()

from models import (
    MenuResponse,
    Order,
    OrderCreate,
    OrderListResponse,
    TranscribeResponse,
)
from services.matching import load_menu, match_extracted_items
from services.orders import frequently_ordered, initialize_orders, list_orders, save_order
from services.transcription import transcribe as whisper_transcribe
from services.extraction import (
    extract_items,
    normalize_audio_mime_type,
    transcribe_and_extract_from_audio,
)

# ── Logging ─────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

# ── App setup ───────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_orders()
    yield


app = FastAPI(
    title="QuickNote API",
    description="Voice-powered food ordering backend",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS — allow the Vite dev server and any other origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routes ──────────────────────────────────────────────────────────────────

@app.get("/api/health")
def health_check():
    """Simple health-check endpoint."""
    return {"status": "ok"}


@app.get("/api/menu", response_model=MenuResponse)
def get_menu():
    """Return the full menu with item names and prices."""
    items = load_menu()
    return MenuResponse(items=items, frequently_ordered=frequently_ordered(items))


@app.post("/api/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(file: UploadFile = File(...)):
    """Accept an audio file, transcribe it and extract food items in a single
    round trip using Gemini multimodal audio, and return a priced order matched against the menu.

    Pipeline:
      1. Gemini Multimodal Audio → transcript + extracted {item: qty} dict (single round-trip)
         (Automatic fallback to Groq Whisper STT + Gemini text extraction if available)
      2. Fuzzy match → canonical menu items with prices
    """
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    mime_type = normalize_audio_mime_type(
        content_type=file.content_type or "",
        filename=file.filename or "",
    )

    transcript = ""
    extracted = {}

    try:
        # Step 1: Direct single-round-trip audio transcription & extraction
        transcript, extracted = await transcribe_and_extract_from_audio(
            audio_bytes=audio_bytes,
            mime_type=mime_type,
        )
    except Exception as direct_exc:
        logger.warning(
            "Gemini direct audio processing failed (%s); attempting fallback via Whisper STT + LLM...",
            direct_exc,
        )
        try:
            transcript = await whisper_transcribe(file, audio_bytes=audio_bytes)
            extracted = extract_items(transcript)
        except Exception as fallback_exc:
            logger.exception("Both direct audio and fallback transcription failed")
            raise HTTPException(
                status_code=503,
                detail=f"Audio transcription & extraction failed: {direct_exc}",
            ) from fallback_exc

    # Step 2 — Fuzzy-match to menu
    order_items = match_extracted_items(extracted)

    return TranscribeResponse(transcript=transcript, items=order_items)


@app.get("/api/orders", response_model=OrderListResponse)
def get_orders():
    """Return all submitted orders."""
    return OrderListResponse(orders=list_orders())


@app.post("/api/orders", response_model=Order, status_code=201)
def create_order(payload: OrderCreate):
    """Submit a finalized order.

    Computes the grand total from the provided items and assigns a
    monotonically increasing order ID.
    """
    if not payload.items:
        raise HTTPException(status_code=400, detail="Order must have at least one item.")

    order = save_order(payload.items)

    logger.info("Order #%d created — %d items, total ₹%d", order.id, len(order.items), order.total)
    return order
