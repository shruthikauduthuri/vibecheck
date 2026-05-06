from __future__ import annotations

import json
import logging
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List

from flask import Flask, Response, jsonify, request
from flask_cors import CORS
from dotenv import load_dotenv

if __package__ in {None, ""}:
    sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.log_noise_reducer import (
    DEFAULT_COST_PER_GB,
    JOB_TTL_SECONDS,
    LogReducerError,
    build_job_from_rows,
    estimate_savings,
    estimate_seconds,
    filter_results,
    generate_report_for_job,
    parse_log_content,
    render_export,
)

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("smart-log-noise-reducer")

app = Flask(__name__)
CORS(app)

executor = ThreadPoolExecutor(max_workers=2)


class JobStore:
    def __init__(self) -> None:
        self._jobs: Dict[str, Dict[str, object]] = {}
        self._lock = threading.Lock()

    def create(self, job_id: str, filename: str, rows_total: int) -> Dict[str, object]:
        now = datetime.now(timezone.utc)
        job = {
            "job_id": job_id,
            "filename": filename,
            "status": "queued",
            "created_at": now.isoformat(),
            "completed_at": None,
            "expires_at": (now + timedelta(seconds=JOB_TTL_SECONDS)).isoformat(),
            "rows_total": rows_total,
            "rows_processed": 0,
            "duration_ms": 0,
            "summary": None,
            "cost_estimate": None,
            "results": [],
        }
        with self._lock:
            self._jobs[job_id] = job
        return job

    def update(self, target_job_id: str, **updates: object) -> None:
        with self._lock:
            if target_job_id in self._jobs:
                self._jobs[target_job_id].update(updates)

    def get(self, job_id: str) -> Dict[str, object] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def queue_depth(self) -> int:
        with self._lock:
            return sum(1 for job in self._jobs.values() if job.get("status") in {"queued", "processing"})


jobs = JobStore()


def read_upload_payload() -> tuple[str, str, int]:
    if "file" in request.files:
        uploaded = request.files["file"]
        content = uploaded.read().decode("utf-8", errors="replace")
        return uploaded.filename or "uploaded-logs.csv", content, len(content.encode("utf-8"))

    payload = request.get_json(silent=True) or {}
    filename = str(payload.get("filename") or "uploaded-logs.csv")
    content = str(payload.get("content") or "")
    size_bytes = int(payload.get("size_bytes") or len(content.encode("utf-8")))
    return filename, content, size_bytes


def run_classification(job_id: str, filename: str, rows: List[Dict[str, str]], size_bytes: int) -> None:
    logger.info(json.dumps({"event": "classification_started", "job_id": job_id, "row_count": len(rows)}))
    jobs.update(job_id, status="processing")
    try:
        job = build_job_from_rows(
            filename,
            rows,
            size_bytes=size_bytes,
            job_id=job_id,
            on_progress=lambda count: jobs.update(job_id, rows_processed=count),
        )
        jobs.update(job_id, **job)
        logger.info(
            json.dumps(
                {
                    "event": "classification_completed",
                    "job_id": job_id,
                    "row_count": len(rows),
                    "duration_ms": job["duration_ms"],
                }
            )
        )
    except Exception as exc:  # pragma: no cover - defensive server boundary
        jobs.update(job_id, status="error", error=str(exc))
        logger.exception(
            json.dumps({"event": "classification_failed", "job_id": job_id, "error_code": type(exc).__name__})
        )


@app.get("/health")
@app.get("/api/health")
def health() -> Response:
    return jsonify(
        {
            "status": "ok",
            "service": "smart-log-noise-reducer-api",
            "worker_queue_depth": jobs.queue_depth(),
            "llm_backend": "gemini" if os.getenv("GEMINI_API_KEY") else "local-fallback",
        }
    )


@app.post("/api/v1/upload")
def upload() -> Response:
    try:
        filename, content, size_bytes = read_upload_payload()
        rows = parse_log_content(filename, content, size_bytes)
    except LogReducerError as exc:
        return jsonify({"error": str(exc)}), 400

    import uuid

    job_id = str(uuid.uuid4())
    job = jobs.create(job_id, filename, len(rows))
    executor.submit(run_classification, job_id, filename, rows, size_bytes)
    return jsonify(
        {
            "job_id": job_id,
            "status": job["status"],
            "rows_total": len(rows),
            "estimated_seconds": estimate_seconds(len(rows)),
        }
    ), 202


@app.get("/api/v1/jobs/<job_id>")
def get_job(job_id: str) -> Response:
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found or expired."}), 404
    return jsonify(job)


@app.get("/api/v1/jobs/<job_id>/status")
def get_job_status(job_id: str) -> Response:
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found or expired."}), 404
    return jsonify(
        {
            "job_id": job_id,
            "status": job["status"],
            "rows_processed": job["rows_processed"],
            "rows_total": job["rows_total"],
            "error": job.get("error"),
        }
    )


@app.get("/api/v1/jobs/<job_id>/export")
def export_job(job_id: str) -> Response:
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found or expired."}), 404
    if job.get("status") != "complete":
        return jsonify({"error": "Job is not complete yet."}), 409

    try:
        filtered = filter_results(job["results"], request.args.get("filter", "all"))  # type: ignore[arg-type]
        body, content_type = render_export(filtered, request.args.get("format", "csv"))
    except LogReducerError as exc:
        return jsonify({"error": str(exc)}), 400

    extension = "json" if content_type == "application/json" else "csv"
    filename = f"{job_id}-classified-logs.{extension}"
    return Response(
        body,
        mimetype=content_type,
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.post("/api/v1/jobs/<job_id>/estimate")
def estimate_job(job_id: str) -> Response:
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found or expired."}), 404

    payload = request.get_json(silent=True) or {}
    summary = job.get("summary") or {}
    reducible_percentage = float(summary.get("reducible_percentage", 0)) if isinstance(summary, dict) else 0
    monthly_volume_gb = float(payload.get("monthly_volume_gb", 0))
    cost_per_gb = float(payload.get("cost_per_gb", DEFAULT_COST_PER_GB))
    return jsonify(
        {
            "monthly_volume_gb": monthly_volume_gb,
            "cost_per_gb": cost_per_gb,
            **estimate_savings(monthly_volume_gb, cost_per_gb, reducible_percentage),
        }
    )


def report_payload_inputs() -> tuple[float, float]:
    payload = request.get_json(silent=True) or {}
    return (
        float(payload.get("monthly_volume_gb", 100)),
        float(payload.get("cost_per_gb", DEFAULT_COST_PER_GB)),
    )


@app.post("/api/v1/report")
def generate_report() -> Response:
    payload = request.get_json(silent=True) or {}
    job = payload.get("job")
    if not isinstance(job, dict):
        return jsonify({"error": "Job payload is required."}), 400

    monthly_volume_gb = float(payload.get("monthly_volume_gb", 100))
    cost_per_gb = float(payload.get("cost_per_gb", DEFAULT_COST_PER_GB))
    return jsonify(generate_report_for_job(job, monthly_volume_gb, cost_per_gb))


@app.post("/api/v1/jobs/<job_id>/report")
def generate_job_report(job_id: str) -> Response:
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found or expired."}), 404

    monthly_volume_gb, cost_per_gb = report_payload_inputs()
    return jsonify(generate_report_for_job(job, monthly_volume_gb, cost_per_gb))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False, use_reloader=False, threaded=True)
