from __future__ import annotations

from api._http import JsonHandler
from backend.log_noise_reducer import DEFAULT_COST_PER_GB, generate_report_for_job


class handler(JsonHandler):
    def do_POST(self) -> None:
        payload = self.read_json()
        job = payload.get("job")
        if not isinstance(job, dict):
            self.send_json({"error": "Job payload is required."}, 400)
            return

        monthly_volume_gb = float(payload.get("monthly_volume_gb", 100))
        cost_per_gb = float(payload.get("cost_per_gb", DEFAULT_COST_PER_GB))
        self.send_json(generate_report_for_job(job, monthly_volume_gb, cost_per_gb))
