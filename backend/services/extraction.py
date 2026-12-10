"""Gemini unified audio transcription & item extraction service.

Uses Google GenAI API (multimodal audio) to transcribe speech and extract
food items with quantities in a SINGLE round-trip. Also provides text-only
extraction for fallback or manual input.
"""

import json
import logging
import os
import re
from typing import Any, Dict, Tuple

logger = logging.getLogger(__name__)

# Module-level Google GenAI client handle
_genai_client = None


def _get_genai_client():
    """Retrieve or initialize the Google GenAI client.

    Raises
    ------
    RuntimeError
        If GEMINI_API_KEY is not set or the google-genai package is not installed.
    """
    global _genai_client
    if _genai_client is not None:
        return _genai_client

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY environment variable is not set. "
            "Please configure your Gemini API key in backend/.env or your environment."
        )

    try:
        from google import genai

        _genai_client = genai.Client(api_key=api_key.strip())
        return _genai_client
    except ImportError as exc:
        raise RuntimeError(
            "The 'google-genai' package is not installed. Please run: pip install google-genai"
        ) from exc


def normalize_audio_mime_type(content_type: str = "", filename: str = "") -> str:
    """Normalize incoming audio Content-Type or file extension to a valid Gemini audio MIME type."""
    if content_type:
        base = content_type.split(";")[0].strip().lower()
        if base in ("audio/wav", "audio/wave", "audio/x-wav"):
            return "audio/wav"
        if base in ("audio/webm", "video/webm"):
            return "audio/webm"
        if base in ("audio/mp3", "audio/mpeg", "audio/mpg"):
            return "audio/mp3"
        if base in ("audio/ogg", "audio/opus", "application/ogg"):
            return "audio/ogg"
        if base in ("audio/m4a", "audio/mp4", "audio/x-m4a", "video/mp4"):
            return "audio/m4a"
        if base in ("audio/aac", "audio/x-aac"):
            return "audio/aac"
        if base in ("audio/flac", "audio/x-flac"):
            return "audio/flac"

    ext = os.path.splitext(filename or "")[1].lower()
    mapping = {
        ".wav": "audio/wav",
        ".webm": "audio/webm",
        ".mp3": "audio/mp3",
        ".ogg": "audio/ogg",
        ".opus": "audio/ogg",
        ".m4a": "audio/m4a",
        ".mp4": "audio/m4a",
        ".aac": "audio/aac",
        ".flac": "audio/flac",
    }
    return mapping.get(ext, "audio/webm")


def _build_audio_prompt() -> str:
    """Build prompt for direct multimodal audio transcription and extraction."""
    return """You are an expert voice ordering assistant for a restaurant.
Listen carefully to the customer's audio recording.

Tasks:
1. Transcribe the customer's speech verbatim in English. If the recording is silent, contains only music/tones, or has no speech, set "transcript" to "".
2. Extract all food items and their respective integer quantities into the "items" dictionary:
   - Clean and correct phonetic misspellings using standard food menu knowledge (e.g. "momozz" -> "Momos", "vege pizaa" -> "Veg Pizza", "briyani" -> "Biryani", "chiken burger" -> "Chicken Burger").
   - Values must be positive integer quantities. If no items or only noise, set "items" to {}.

Respond ONLY with a JSON object in this exact schema:
{
  "transcript": "<verbatim transcribed customer speech>",
  "items": {
    "<Cleaned Item Name>": <integer quantity>
  }
}
Do not include markdown code fences or any other text.
"""


def _build_text_prompt(text: str) -> str:
    """Build the instruction prompt for food item and quantity extraction from text."""
    return f"""You are an expert at reading messy food orders and extracting structured data.
Given transcribed audio text of a customer order, extract all food items and their respective quantities.
Misspellings and phonetic transcriptions are common; correct them using food knowledge.

Respond ONLY with a JSON object where the keys are the cleaned item names and the values are integer quantities.
Do not wrap in markdown or add explanations.

Examples:
Input: "3 momozz, 2 vege pizaa, 1 briyani"
Output: {{"Momos": 3, "Veg Pizza": 2, "Biryani": 1}}

Input: "1 chiken burger and 4 veg momos"
Output: {{"Chicken Burger": 1, "Veg Momos": 4}}

Input: "2 chicken juicy burger 5 veg pizza 7 burrito and 66 veg momos"
Output: {{"Chicken juicy burger": 2, "Veg Pizza": 5, "Burrito": 7, "Veg Momos": 66}}

Input: "Veg sandwich, 4 veg pizza, 18 burritos"
Output: {{"Veg sandwich": 1, "Veg Pizza": 4, "Burrito": 18}}

Customer order:
"{text}"
"""


def _clean_json_str(raw: str) -> str:
    """Strip code fences and whitespace from LLM output."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
        cleaned = cleaned.strip()
    return cleaned


def _parse_audio_response(raw: str) -> Tuple[str, Dict[str, int]]:
    """Parse unified transcript and items dictionary from Gemini audio response."""
    cleaned = _clean_json_str(raw)
    data: Any = None
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
        else:
            raise ValueError(f"Could not parse valid JSON from model output: {raw}")

    transcript = ""
    items: Dict[str, int] = {}

    if isinstance(data, dict):
        transcript = str(data.get("transcript", "")).strip()
        raw_items = data.get("items", {})

        if isinstance(raw_items, dict):
            for k, v in raw_items.items():
                try:
                    items[str(k).strip()] = int(v)
                except (ValueError, TypeError):
                    items[str(k).strip()] = 1
        elif isinstance(raw_items, list):
            for entry in raw_items:
                if isinstance(entry, dict):
                    name = (
                        entry.get("item")
                        or entry.get("name")
                        or entry.get("item_name")
                        or entry.get("food")
                    )
                    qty = (
                        entry.get("qty")
                        or entry.get("quantity")
                        or entry.get("count")
                        or 1
                    )
                    if name:
                        try:
                            items[str(name).strip()] = int(qty)
                        except (ValueError, TypeError):
                            items[str(name).strip()] = 1

    return transcript, items


def _parse_items_dict(raw: str) -> Dict[str, int]:
    """Parse item dictionary from text-based LLM response."""
    cleaned = _clean_json_str(raw)
    data: Any = None
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"(\{[^}]*\}|\[[^\]]*\])", cleaned, re.DOTALL)
        if match:
            data = json.loads(match.group(1))
        else:
            raise ValueError(f"Could not parse valid JSON from model output: {raw}")

    result: Dict[str, int] = {}
    if isinstance(data, dict):
        for key, val in data.items():
            try:
                result[str(key).strip()] = int(val)
            except (ValueError, TypeError):
                result[str(key).strip()] = 1
    elif isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict):
                item_name = (
                    entry.get("item")
                    or entry.get("name")
                    or entry.get("item_name")
                )
                qty = entry.get("qty") or entry.get("quantity") or 1
                if item_name:
                    try:
                        result[str(item_name).strip()] = int(qty)
                    except (ValueError, TypeError):
                        result[str(item_name).strip()] = 1
    return result


async def transcribe_and_extract_from_audio(
    audio_bytes: bytes,
    mime_type: str = "audio/webm",
) -> Tuple[str, Dict[str, int]]:
    """Transcribe audio and extract food items in a single call using Gemini.

    Parameters
    ----------
    audio_bytes : bytes
        Raw bytes of the recorded audio file.
    mime_type : str
        Audio MIME type, e.g. "audio/webm" or "audio/wav".

    Returns
    -------
    Tuple[str, Dict[str, int]]
        (transcription_text, {item_name: quantity})
    """
    if not audio_bytes:
        return "", {}

    from google.genai import types

    client = _get_genai_client()
    primary_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    fallback_models = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"]
    models_to_try = [primary_model] + [m for m in fallback_models if m != primary_model]

    audio_part = types.Part.from_bytes(data=audio_bytes, mime_type=mime_type)
    prompt = _build_audio_prompt()

    last_error = None
    for model in models_to_try:
        logger.info(
            "Transcribing and extracting directly from audio via Gemini (%s, %s, %d bytes)...",
            model,
            mime_type,
            len(audio_bytes),
        )
        try:
            response = client.models.generate_content(
                model=model,
                contents=[audio_part, prompt],
                config={
                    "response_mime_type": "application/json",
                    "temperature": 0.0,
                },
            )

            raw_output = response.text or "{}"
            logger.debug("Gemini audio output: %s", raw_output)

            transcript, items = _parse_audio_response(raw_output)
            logger.info(
                "Direct audio processing succeeded: transcript='%s', items=%s",
                transcript,
                items,
            )
            return transcript, items
        except Exception as exc:
            err_str = str(exc)
            if any(k in err_str.lower() for k in ("not_found", "404", "unavailable", "503")):
                logger.warning("Model '%s' failed (%s), trying fallback model...", model, exc)
                last_error = exc
                continue
            logger.exception("Gemini direct audio extraction failed with model %s: %s", model, exc)
            raise RuntimeError(f"Gemini audio extraction error: {exc}") from exc

    raise RuntimeError(f"Gemini audio extraction error (all models failed): {last_error}")


def extract_items(text: str) -> Dict[str, int]:
    """Call Gemini LLM to extract food items and quantities from transcribed text.

    Parameters
    ----------
    text : str
        Transcribed audio text.

    Returns
    -------
    dict
        Mapping of item name -> quantity, e.g. {"Chicken Burger": 2}.
    """
    if not text or not text.strip():
        return {}

    client = _get_genai_client()
    primary_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    fallback_models = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"]
    models_to_try = [primary_model] + [m for m in fallback_models if m != primary_model]

    last_error = None
    prompt = _build_text_prompt(text)

    for model in models_to_try:
        logger.info("Extracting items from transcript via Gemini LLM (%s)...", model)
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "temperature": 0.0,
                },
            )

            raw_output = response.text or "{}"
            extracted = _parse_items_dict(raw_output)
            logger.info("Extracted %d items from text: %s", len(extracted), extracted)
            return extracted
        except Exception as exc:
            err_str = str(exc)
            if any(k in err_str.lower() for k in ("not_found", "404", "unavailable", "503")):
                logger.warning("Model '%s' failed (%s), trying fallback...", model, exc)
                last_error = exc
                continue
            logger.exception("Gemini text extraction failed with model %s: %s", model, exc)
            raise RuntimeError(f"Gemini text extraction error: {exc}") from exc

    raise RuntimeError(f"Gemini text extraction error (all models failed): {last_error}")
