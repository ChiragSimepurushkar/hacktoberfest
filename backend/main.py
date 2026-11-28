"""Lab Twin — FastAPI backend.

Single responsibility: POST /extract
  image → classify → extract → pydantic-validate (+ retry) → JSON response
"""
import json

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from models.free_body import FreeBodyDiagram
from models.circuit import Circuit
from models.state_machine import StateMachine
from services import db
from services.gemma import classify_image, extract_diagram, answer_question, MAX_RETRIES
from services.preprocess import preprocess_image

app = FastAPI(title="Lab Twin API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # restrict in production
    allow_methods=["*"],
    allow_headers=["*"],
)

db.init_db()

_SCHEMA_MAP = {
    "free_body":     FreeBodyDiagram,
    "circuit":       Circuit,
    "state_machine": StateMachine,
}


class ChatRequest(BaseModel):
    diagram_type: str
    diagram_data: dict
    question: str
    analysis_id: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/analyses")
def list_analyses():
    return {"status": "ok", "analyses": db.list_analyses()}


@app.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str):
    record = db.get_analysis(analysis_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    return {"status": "ok", **record}


@app.delete("/analyses/{analysis_id}")
def delete_analysis(analysis_id: str):
    if not db.delete_analysis(analysis_id):
        raise HTTPException(status_code=404, detail="Analysis not found.")
    return {"status": "ok"}


@app.post("/chat")
async def chat(req: ChatRequest):
    """AI Tutor follow-up Q&A about an already-extracted diagram."""
    if not req.question.strip():
        return {"status": "error", "message": "Question is empty."}

    try:
        answer = answer_question(req.diagram_type, req.diagram_data, req.question)
    except Exception as exc:
        return {"status": "error", "message": f"Chat failed: {exc}"}

    if req.analysis_id:
        db.save_chat_message(req.analysis_id, "user", req.question)
        db.save_chat_message(req.analysis_id, "gemma", answer)

    return {"status": "ok", "answer": answer}


@app.post("/extract")
async def extract(image: UploadFile = File(...)):
    image_bytes = await image.read()
    if not image_bytes:
        return {"status": "error", "message": "Uploaded image file is empty."}

    # Preprocess image (EXIF rotate, contrast, sharpness)
    try:
        processed_bytes = preprocess_image(image_bytes)
    except Exception:
        # Fall back to raw bytes if preprocessing fails on unconventional format
        processed_bytes = image_bytes

    # 1. Classify
    try:
        diagram_type = classify_image(processed_bytes)
    except Exception as exc:
        return {"status": "error", "message": f"Classification failed: {exc}"}

    if diagram_type not in _SCHEMA_MAP:
        return {"status": "unsupported", "message": "No recognizable free-body, circuit, or state-machine diagram found."}

    # 2. Get schema for this type
    model_cls = _SCHEMA_MAP[diagram_type]
    schema_json = json.dumps(model_cls.model_json_schema())

    # 3. Extract + validate with self-repair retry
    last_error = ""
    for attempt in range(MAX_RETRIES + 1):
        try:
            raw = extract_diagram(diagram_type, processed_bytes, schema_json, error_feedback=last_error)
        except Exception as exc:
            last_error = str(exc)
            continue

        if isinstance(raw, dict) and "needs_clarification" in raw:
            return {
                "status": "needs_clarification",
                "message": raw["needs_clarification"],
            }

        try:
            validated = model_cls.model_validate(raw)
            dumped = validated.model_dump(by_alias=True)
            analysis_id = db.save_analysis(diagram_type, dumped)
            return {
                "status": "ok",
                "diagram_type": diagram_type,
                "data": dumped,
                "id": analysis_id,
            }
        except Exception as exc:
            last_error = str(exc)

    return {
        "status": "error",
        "message": f"Could not extract valid structure after {MAX_RETRIES} retries.",
        "last_error": last_error,
    }
