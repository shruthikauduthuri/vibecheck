from __future__ import annotations

from datetime import datetime, timezone

from api._http import JsonHandler

FEEDBACK_LOG = []


class handler(JsonHandler):
    def do_POST(self) -> None:
        payload = self.read_json()
        rating = payload.get("rating")
        if rating not in {"up", "down"}:
            self.send_json({"error": "Rating must be 'up' or 'down'."}, 400)
            return

        FEEDBACK_LOG.append(
            {
                "translation_id": str(payload.get("translation_id", "")),
                "rating": rating,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.send_json({"status": "ok"})
