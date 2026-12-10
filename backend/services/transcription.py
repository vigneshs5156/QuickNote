"""Groq Speech-to-Text transcription service.

Uses Groq Cloud's ultra-fast Whisper API (whisper-large-v3-turbo) to transcribe audio.
Supports in-memory file streaming directly to the Groq API without writing to disk.
"""

import logging
import os
from typing import Optional

from fastapi import UploadFile

logger = logging.getLogger(__name__)

# Module-level Groq client handle
_groq_client = None


def _get_groq_client():
    """Retrieve or initialize the Groq client.

    Raises
    ------
    RuntimeError
        If GROQ_API_KEY is not set or the groq package is not installed.
    """
    global _groq_client
    if _groq_client is not None:
        return _groq_client

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY environment variable is not set. "
            "Please configure your Groq API key in backend/.env or your environment."
        )

    try:
        from groq import Groq

        _groq_client = Groq(api_key=api_key)
        return _groq_client
    except ImportError as exc:
        raise RuntimeError(
            "The 'groq' package is not installed. Please run: pip install groq"
        ) from exc


async def transcribe(file: UploadFile, audio_bytes: Optional[bytes] = None) -> str:
    """Transcribe an uploaded audio file using Groq's Whisper API.

    Parameters
    ----------
    file : UploadFile
        Uploaded audio file from FastAPI request.
    audio_bytes : Optional[bytes]
        Pre-read audio bytes, if already consumed.

    Returns
    -------
    str
        Transcribed English text.

    Raises
    ------
    RuntimeError
        If Groq is not configured or transcription fails.
    """
    client = _get_groq_client()
    model = os.getenv("GROQ_AUDIO_MODEL", "whisper-large-v3-turbo")

    filename = file.filename or "recording.wav"
    if audio_bytes is None:
        audio_bytes = await file.read()

    if not audio_bytes:
        raise ValueError("Uploaded audio file is empty.")

    logger.info("Sending audio (%d bytes, %s) to Groq Whisper (%s)...", len(audio_bytes), filename, model)

    try:
        # Pass file as an in-memory tuple: (filename, file_bytes)
        transcription = client.audio.transcriptions.create(
            model=model,
            file=(filename, audio_bytes),
            response_format="json",
            language="en",
            temperature=0.0,
        )
        transcript_text = transcription.text.strip()
        logger.info("Transcription successful: '%s'", transcript_text)
        return transcript_text
    except Exception as exc:
        logger.exception("Groq transcription request failed: %s", exc)
        raise RuntimeError(f"Groq STT failed: {exc}") from exc
