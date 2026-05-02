from __future__ import annotations

from api._http import JsonHandler


class handler(JsonHandler):
    def do_GET(self) -> None:
        self.send_json({"status": "ok", "service": "vibecheck-api"})
