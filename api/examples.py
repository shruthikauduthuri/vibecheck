from __future__ import annotations

from api._http import JsonHandler
from backend.translator import EXAMPLES


class handler(JsonHandler):
    def do_GET(self) -> None:
        self.send_json({"examples": EXAMPLES})
