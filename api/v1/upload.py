from __future__ import annotations

import base64

from api._http import JsonHandler
from backend.log_noise_reducer import LogReducerError, analyze_log_file


class handler(JsonHandler):
    def do_POST(self) -> None:
        payload = self.read_json()
        filename = str(payload.get("filename") or "uploaded-logs.csv")
        if payload.get("content_base64"):
            content = base64.b64decode(str(payload["content_base64"]))
            size_bytes = int(payload.get("size_bytes") or len(content))
        else:
            content = str(payload.get("content") or "")
            size_bytes = int(payload.get("size_bytes") or len(content.encode("utf-8")))

        try:
            job = analyze_log_file(filename, content, size_bytes)
        except LogReducerError as exc:
            self.send_json({"error": str(exc)}, 400)
            return

        self.send_json(
            {
                "job_id": job["job_id"],
                "status": "complete",
                "rows_total": job["rows_total"],
                "estimated_seconds": 0,
                "job": job,
            },
            200,
        )
