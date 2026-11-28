"""Gemma 4 service — classify and extract diagrams via the Gemini API."""
import json
import os
import re
from functools import lru_cache

from google import genai
from google.genai import types
from dotenv import load_dotenv

from prompts.classify import CLASSIFY_PROMPT, VALID_TYPES
from prompts.free_body import FREE_BODY_EXTRACTION_PROMPT
from prompts.circuit import CIRCUIT_EXTRACTION_PROMPT
from prompts.state_machine import STATE_MACHINE_EXTRACTION_PROMPT
from prompts.chat import CHAT_PROMPT

load_dotenv()

MAX_RETRIES = 2

_EXTRACTION_PROMPTS = {
    "free_body":     FREE_BODY_EXTRACTION_PROMPT,
    "circuit":       CIRCUIT_EXTRACTION_PROMPT,
    "state_machine": STATE_MACHINE_EXTRACTION_PROMPT,
}

_MODEL_NAME = os.getenv("GEMMA_MODEL", "gemma-4-26b-a4b-it")
# Optional: if set, a second model to retry against when the primary errors
# out (rate limit, transient 5xx, etc). Off by default — an unconfigured
# fallback is strictly no worse than today's single-model behavior, since
# it's only ever reached after the primary call has already failed.
_FALLBACK_MODEL_NAME = os.getenv("FALLBACK_MODEL", "")


@lru_cache(maxsize=1)
def _get_client() -> genai.Client:
    """Initialise and cache the Gemini client once per process."""
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"])


def _call_model(contents, config):
    """Call the primary model, retrying once against FALLBACK_MODEL on error."""
    client = _get_client()
    try:
        return client.models.generate_content(model=_MODEL_NAME, contents=contents, config=config)
    except Exception as exc:
        if not _FALLBACK_MODEL_NAME:
            raise
        print(f"[gemma] Primary model '{_MODEL_NAME}' failed ({exc}); retrying with fallback '{_FALLBACK_MODEL_NAME}'.")
        return client.models.generate_content(model=_FALLBACK_MODEL_NAME, contents=contents, config=config)


def _normalize_diagram_type(text: str) -> str:
    """Keyword-based fallback classification when the model's one-word
    answer doesn't literally contain a type name (e.g. it says "FBD" or
    "this is a schematic" instead of "free_body"/"circuit")."""
    t = text.lower().replace("-", " ").replace("_", " ")

    if any(k in t for k in [
        "free body", "body mass", "fbd", "force", "incline", "ramp",
        "normal force", "friction", "gravity", "mass on", "block on", "mechanics",
    ]):
        return "free_body"

    if any(k in t for k in [
        "circuit", "schematic", "resistor", "battery", "voltage", "current",
        "nodal", "electronic", "capacitor", "inductor", "switch", "ohm", "kirchhoff",
    ]):
        return "circuit"

    if any(k in t for k in [
        "state machine", "automata", "automaton", "fsm", "dfa", "nfa",
        "transition", "state", "states", "flowchart", "turing",
    ]):
        return "state_machine"

    return "unsupported"


def _parse_json_safely(text: str) -> dict:
    """Extract and parse JSON from text that might contain markdown fences
    or stray commentary around the JSON body."""
    text = text.strip()

    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except Exception:
            pass

    first, last = text.find("{"), text.rfind("}")
    if first != -1 and last != -1:
        try:
            return json.loads(text[first:last + 1])
        except Exception:
            pass

    return json.loads(text)


def _to_float(val, default: float = 0.0) -> float:
    """Coerce a number or a string like '10 N' / '4 Ω' / '30 deg' to a float."""
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        m = re.search(r"[-+]?\d*\.?\d+", val)
        if m:
            try:
                return float(m.group(0))
            except ValueError:
                pass
    return default


def _sanitize_numeric_fields(diagram_type: str, raw: dict) -> dict:
    """Coerce loosely-typed numeric fields (e.g. magnitude: "10 N") to plain
    floats before Pydantic validation, so a stray unit suffix doesn't burn a
    retry. Leaves everything else (structure, labels, audit) untouched —
    schema validation still does the real correctness checking."""
    if not isinstance(raw, dict):
        return raw

    if diagram_type == "free_body":
        for f in raw.get("forces") or []:
            if isinstance(f, dict):
                if "magnitude" in f:
                    f["magnitude"] = _to_float(f["magnitude"])
                if "angle" in f:
                    f["angle"] = _to_float(f["angle"])
        if "mass" in raw:
            raw["mass"] = _to_float(raw["mass"], 1.0)
        if "friction_coeff" in raw and raw["friction_coeff"] is not None:
            raw["friction_coeff"] = _to_float(raw["friction_coeff"])

    elif diagram_type == "circuit":
        for c in raw.get("components") or []:
            if isinstance(c, dict) and "value" in c:
                c["value"] = _to_float(c["value"])

    return raw


def _image_mime(image_bytes: bytes) -> str:
    """Detect image MIME type from magic bytes (imghdr removed in Python 3.13)."""
    if image_bytes[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if image_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if image_bytes[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"  # safe default for camera shots


def _image_part(image_bytes: bytes) -> types.Part:
    """Build an inline-data Part from raw image bytes."""
    return types.Part.from_bytes(data=image_bytes, mime_type=_image_mime(image_bytes))


def classify_image(image_bytes: bytes) -> str:
    """Return one of: free_body | circuit | state_machine | unsupported."""
    response = _call_model(
        contents=[CLASSIFY_PROMPT, _image_part(image_bytes)],
        config=types.GenerateContentConfig(
            temperature=0.0,
            # This model emits a hidden thinking trace before its answer and
            # doesn't support thinking_budget=0 (400 INVALID_ARGUMENT), so the
            # cap has to cover the thought tokens too, not just the one-word
            # reply — 16 was silently eating the whole budget on the trace
            # and leaving response.text == None for every image.
            max_output_tokens=1024,
        ),
    )
    result = (response.text or "").strip().lower()
    # Guard against any extra punctuation / whitespace the model may add
    for candidate in VALID_TYPES:
        if candidate in result:
            return candidate
    # The model didn't say the type name verbatim (e.g. "FBD" or "this looks
    # like a schematic") — fall back to keyword matching before giving up.
    return _normalize_diagram_type(result)


def extract_diagram(
    diagram_type: str,
    image_bytes: bytes,
    schema_json: str,
    error_feedback: str = "",
) -> dict:
    """
    Call Gemma with the type-specific extraction prompt.
    Returns the parsed JSON dict (not yet validated against pydantic).
    Pass error_feedback on retries to trigger the self-repair path.
    """
    base_prompt = _EXTRACTION_PROMPTS[diagram_type]

    repair_section = ""
    if error_feedback:
        repair_section = (
            "\n\nPREVIOUS ATTEMPT FAILED SCHEMA VALIDATION.\n"
            f"Validation error: {error_feedback}\n"
            "Fix the error and return corrected JSON only."
        )

    prompt = base_prompt.format(schema=schema_json, error_feedback=repair_section)

    response = _call_model(
        contents=[prompt, _image_part(image_bytes)],
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
        ),
    )
    raw = _parse_json_safely((response.text or "").strip())
    return _sanitize_numeric_fields(diagram_type, raw)


def answer_question(diagram_type: str, diagram_data: dict, question: str) -> str:
    """
    Answer a student's follow-up question about an already-extracted diagram
    (the AI Tutor chat). Text-only — no image call needed since the full
    extracted structure (including the audit block) is already available.
    """
    prompt = CHAT_PROMPT.format(
        diagram_type=diagram_type,
        diagram_json=json.dumps(diagram_data, indent=2),
        question=question,
    )

    response = _call_model(
        contents=[prompt],
        config=types.GenerateContentConfig(
            temperature=0.3,
            max_output_tokens=2048,
        ),
    )
    text = (response.text or "").strip()
    if not text:
        raise RuntimeError("Gemma returned an empty response.")
    return text
