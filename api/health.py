from __future__ import annotations

import os

from api._http import JsonHandler


class handler(JsonHandler):
    def do_GET(self) -> None:
        self.send_json(
            {
                "status": "ok",
                "service": "smart-log-noise-reducer-api",
                "worker_queue_depth": 0,
                "llm_backend": "gemini" if os.getenv("GEMINI_API_KEY") else "local-fallback",
            }
        )
