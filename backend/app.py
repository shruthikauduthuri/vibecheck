from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

from flask import Flask, jsonify, request
from flask_cors import CORS
from dotenv import load_dotenv

from backend.translator import EXAMPLES, MAX_CHARS, REPLACEMENTS, build_translation_response

load_dotenv()

app = Flask(__name__)
CORS(app)

FEEDBACK_LOG: List[Dict[str, str]] = []


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "service": "vibecheck-api"})


@app.get("/api/examples")
def examples():
    return jsonify({"examples": EXAMPLES})


@app.post("/api/translate")
def translate():
    payload = request.get_json(silent=True) or {}
    text = str(payload.get("text", "")).strip()
    direction = payload.get("direction", "to_genz")
    include_glossary = bool(payload.get("include_glossary", True))

    if not text:
        return jsonify({"error": "Text is required."}), 400

    if len(text) > MAX_CHARS:
        return jsonify({"error": f"Text must be {MAX_CHARS} characters or fewer."}), 400

    if direction not in REPLACEMENTS:
        return jsonify({"error": "Invalid translation direction."}), 400

    return jsonify(build_translation_response(text, direction, include_glossary))


@app.post("/api/feedback")
def feedback():
    payload = request.get_json(silent=True) or {}
    rating = payload.get("rating")
    if rating not in {"up", "down"}:
        return jsonify({"error": "Rating must be 'up' or 'down'."}), 400

    FEEDBACK_LOG.append(
        {
            "translation_id": str(payload.get("translation_id", "")),
            "rating": rating,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False, use_reloader=False)
