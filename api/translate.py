from __future__ import annotations

from api._http import JsonHandler
from backend.translator import MAX_CHARS, REPLACEMENTS, build_translation_response


class handler(JsonHandler):
    def do_POST(self) -> None:
        payload = self.read_json()
        text = str(payload.get("text", "")).strip()
        direction = payload.get("direction", "to_genz")
        include_glossary = bool(payload.get("include_glossary", True))

        if not text:
            self.send_json({"error": "Text is required."}, 400)
            return

        if len(text) > MAX_CHARS:
            self.send_json({"error": f"Text must be {MAX_CHARS} characters or fewer."}, 400)
            return

        if direction not in REPLACEMENTS:
            self.send_json({"error": "Invalid translation direction."}, 400)
            return

        self.send_json(build_translation_response(text, direction, include_glossary))
