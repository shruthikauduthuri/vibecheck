from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Sequence, Tuple

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 50_000
DEFAULT_COST_PER_GB = 2.76
JOB_TTL_SECONDS = 60 * 60
BATCH_SIZE = 20
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

CATEGORY_HIGH = "High-Value"
CATEGORY_LOW = "Low-Value"
CATEGORY_NOISE = "Noise"
CATEGORIES = (CATEGORY_HIGH, CATEGORY_LOW, CATEGORY_NOISE)

HIGH_VALUE_PATTERNS: Sequence[Tuple[str, str, int]] = (
    (r"\bcritical\b|\bhigh\b|\bemergency\b|\bfatal\b", "high severity", 3),
    (r"\bfailed login\b|\bauthentication failure\b|\blogin failed\b|\b4625\b", "failed authentication", 4),
    (r"\bunauthori[sz]ed\b|\baccess denied\b|\bpermission denied\b|\b403\b|\b401\b", "access denial", 3),
    (r"\bblocked\b|\bfirewall deny\b|\bdeny\b|\bdropped\b", "blocked traffic", 3),
    (r"\bmalware\b|\bransomware\b|\btrojan\b|\bvirus\b|\bthreat\b|\bintrusion\b", "malware or intrusion indicator", 5),
    (r"\bbrute force\b|\bcredential stuffing\b|\bpassword spray\b", "credential attack pattern", 5),
    (r"\bprivilege escalation\b|\bsudo\b|\broot\b|\badmin\b|\b4740\b", "privileged activity", 3),
    (r"\bexfiltration\b|\bdata leak\b|\bunusual download\b|\bimpossible travel\b", "exfiltration or anomaly signal", 5),
    (r"\bpowershell\b|\bcmd\.exe\b|\b4688\b|\bsuspicious process\b", "suspicious process execution", 4),
    (r"\balert\b|\banomaly\b|\bsuspicious\b|\bcompromise\b", "security alert language", 3),
)

NOISE_PATTERNS: Sequence[Tuple[str, str, int]] = (
    (r"\bheartbeat\b|\bkeepalive\b|\bping\b", "heartbeat traffic", 4),
    (r"\bhealth[-_ ]?check\b|\b/health\b|\bliveness\b|\breadiness\b", "health-check endpoint", 4),
    (r"\bdebug\b|\btrace\b|\bverbose\b", "debug-level telemetry", 3),
    (r"\bmetrics?\b|\btelemetry\b|\bscrape\b|\bpolling\b", "routine metrics collection", 3),
    (r"\b200\b|\bok\b|\bsuccess\b|\bsucceeded\b", "successful routine response", 1),
    (r"\bcron\b.*\bcompleted\b|\bjob\b.*\bcompleted\b", "routine scheduled job", 2),
)

LOW_VALUE_PATTERNS: Sequence[Tuple[str, str, int]] = (
    (r"\binfo\b|\bnotice\b", "informational event", 2),
    (r"\bwarn(?:ing)?\b|\bdegraded\b|\bretry\b|\btimeout\b", "operational warning", 3),
    (r"\bdeploy(?:ment)?\b|\brelease\b|\bbuild\b", "deployment activity", 2),
    (r"\bbackup\b|\bsnapshot\b|\brotation\b", "maintenance activity", 2),
    (r"\bservice restarted\b|\brestart\b|\bscaling\b", "service lifecycle event", 2),
    (r"\bconfig(?:uration)?\b|\bpolicy updated\b", "configuration activity", 2),
)


class LogReducerError(ValueError):
    """Raised for user-correctable ingestion or export errors."""


class ReportGenerationError(RuntimeError):
    """Raised when an LLM report request fails."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat()


def normalize_filename(filename: str) -> str:
    return (filename or "uploaded-logs").strip() or "uploaded-logs"


def detect_format(filename: str, content: str) -> str:
    lowered = normalize_filename(filename).lower()
    if lowered.endswith(".csv"):
        return "csv"
    if lowered.endswith(".json"):
        return "json"

    stripped = content.lstrip()
    if stripped.startswith("[") or stripped.startswith("{"):
        return "json"
    if "," in content.splitlines()[0:1][0]:
        return "csv"
    raise LogReducerError("Upload a CSV or JSON log file.")


def ensure_size_limit(size_bytes: int) -> None:
    if size_bytes > MAX_FILE_BYTES:
        max_mb = MAX_FILE_BYTES // (1024 * 1024)
        raise LogReducerError(f"File must be {max_mb}MB or smaller.")


def flatten_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def normalize_row(row: object, index: int) -> Dict[str, str]:
    if isinstance(row, dict):
        normalized = {str(key): flatten_value(value) for key, value in row.items()}
        return normalized or {"message": ""}
    return {"message": flatten_value(row), "row_index": str(index)}


def parse_csv(content: str) -> List[Dict[str, str]]:
    stream = io.StringIO(content)
    reader = csv.DictReader(stream)
    if not reader.fieldnames:
        raise LogReducerError("CSV files must include a header row.")

    rows: List[Dict[str, str]] = []
    for index, row in enumerate(reader):
        if index >= MAX_ROWS:
            raise LogReducerError(f"Files are limited to {MAX_ROWS:,} rows.")
        normalized = {str(key): flatten_value(value) for key, value in row.items() if key is not None}
        if any(value for value in normalized.values()):
            rows.append(normalized)

    if not rows:
        raise LogReducerError("No log rows were found in the CSV file.")
    return rows


def extract_json_records(payload: object) -> Iterable[object]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("logs", "events", "records", "data", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
        return [payload]
    raise LogReducerError("JSON logs must be an object or an array of objects.")


def parse_json(content: str) -> List[Dict[str, str]]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LogReducerError(f"Malformed JSON: {exc.msg}.") from exc

    rows = [normalize_row(row, index) for index, row in enumerate(extract_json_records(payload))]
    if len(rows) > MAX_ROWS:
        raise LogReducerError(f"Files are limited to {MAX_ROWS:,} rows.")
    if not rows:
        raise LogReducerError("No log rows were found in the JSON file.")
    return rows


def parse_log_content(filename: str, content: str, size_bytes: int | None = None) -> List[Dict[str, str]]:
    if not isinstance(content, str) or not content.strip():
        raise LogReducerError("The uploaded file is empty.")

    encoded_size = len(content.encode("utf-8")) if size_bytes is None else int(size_bytes)
    ensure_size_limit(encoded_size)

    file_format = detect_format(filename, content)
    return parse_csv(content) if file_format == "csv" else parse_json(content)


def row_search_text(row: Dict[str, str]) -> str:
    pairs = [f"{key}={value}" for key, value in row.items()]
    return " ".join(pairs).lower()


def score_patterns(text: str, patterns: Sequence[Tuple[str, str, int]]) -> Tuple[int, List[str]]:
    score = 0
    signals: List[str] = []
    for pattern, label, weight in patterns:
        if re.search(pattern, text, flags=re.IGNORECASE):
            score += weight
            signals.append(label)
    return score, signals


def confidence_from_score(score: int, runner_up: int) -> float:
    spread = max(0, score - runner_up)
    confidence = 0.56 + (score * 0.055) + (spread * 0.035)
    return round(min(0.96, max(0.52, confidence)), 2)


def unique_signals(signals: Sequence[str], limit: int = 3) -> List[str]:
    seen = set()
    unique: List[str] = []
    for signal in signals:
        if signal not in seen:
            seen.add(signal)
            unique.append(signal)
        if len(unique) == limit:
            break
    return unique


def explain(category: str, signals: Sequence[str]) -> str:
    signal_text = ", ".join(unique_signals(signals)) if signals else "general log context"
    if category == CATEGORY_HIGH:
        return (
            f"Matched threat-relevant indicators such as {signal_text}. "
            "Route this row to the SIEM for detection and investigation."
        )
    if category == CATEGORY_LOW:
        return (
            f"This row has operational value ({signal_text}) but no direct threat indicator. "
            "It can usually be kept searchable outside the highest-cost SIEM path."
        )
    return (
        f"Routine telemetry pattern detected ({signal_text}). "
        "This row is a strong candidate for suppression or archive-only routing."
    )


def classify_row(row: Dict[str, str], row_index: int) -> Dict[str, object]:
    text = row_search_text(row)
    high_score, high_signals = score_patterns(text, HIGH_VALUE_PATTERNS)
    noise_score, noise_signals = score_patterns(text, NOISE_PATTERNS)
    low_score, low_signals = score_patterns(text, LOW_VALUE_PATTERNS)

    if high_score >= max(noise_score + 1, low_score) and high_score > 0:
        category = CATEGORY_HIGH
        winning_score = high_score
        signals = high_signals
    elif noise_score >= max(high_score, low_score) and noise_score > 0:
        category = CATEGORY_NOISE
        winning_score = noise_score
        signals = noise_signals
    elif low_score > 0:
        category = CATEGORY_LOW
        winning_score = low_score
        signals = low_signals
    else:
        category = CATEGORY_LOW
        winning_score = 1
        signals = ["unclassified operational telemetry"]

    runner_up = sorted([high_score, low_score, noise_score], reverse=True)[1]
    return {
        "row_index": row_index,
        "classification": category,
        "explanation": explain(category, signals),
        "confidence_score": confidence_from_score(winning_score, runner_up),
        "signals": unique_signals(signals),
        "original": row,
    }


def classify_rows(
    rows: Sequence[Dict[str, str]],
    on_progress: Callable[[int], None] | None = None,
) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        for offset, row in enumerate(batch):
            results.append(classify_row(row, start + offset))
        if on_progress:
            on_progress(len(results))
    return results


def summarize_results(results: Sequence[Dict[str, object]]) -> Dict[str, object]:
    total = len(results)
    counts = {category: 0 for category in CATEGORIES}
    for result in results:
        counts[str(result["classification"])] += 1

    distribution = {
        category: {
            "count": counts[category],
            "percentage": round((counts[category] / total) * 100, 1) if total else 0,
        }
        for category in CATEGORIES
    }
    reducible_count = counts[CATEGORY_LOW] + counts[CATEGORY_NOISE]
    return {
        "total_rows": total,
        "counts": counts,
        "distribution": distribution,
        "reducible_rows": reducible_count,
        "reducible_percentage": round((reducible_count / total) * 100, 1) if total else 0,
    }


def estimate_savings(monthly_volume_gb: float, cost_per_gb: float, reducible_percentage: float) -> Dict[str, float]:
    safe_volume = max(0.0, float(monthly_volume_gb or 0))
    safe_cost = max(0.0, float(cost_per_gb or DEFAULT_COST_PER_GB))
    reducible_ratio = min(1.0, max(0.0, reducible_percentage / 100))
    monthly_current = safe_volume * safe_cost
    monthly_savings = monthly_current * reducible_ratio
    monthly_after = monthly_current - monthly_savings
    return {
        "monthly_current": round(monthly_current, 2),
        "monthly_savings": round(monthly_savings, 2),
        "monthly_after": round(monthly_after, 2),
        "annual_savings": round(monthly_savings * 12, 2),
    }


def build_job_from_rows(
    filename: str,
    rows: Sequence[Dict[str, str]],
    *,
    size_bytes: int = 0,
    job_id: str | None = None,
    on_progress: Callable[[int], None] | None = None,
) -> Dict[str, object]:
    started_at = time.perf_counter()
    created_at = iso_now()
    results = classify_rows(rows, on_progress=on_progress)
    summary = summarize_results(results)
    default_volume = max(0.01, round((size_bytes or 0) / (1024 * 1024 * 1024), 4))
    estimate = estimate_savings(default_volume, DEFAULT_COST_PER_GB, float(summary["reducible_percentage"]))
    duration_ms = int((time.perf_counter() - started_at) * 1000)

    return {
        "job_id": job_id or str(uuid.uuid4()),
        "filename": normalize_filename(filename),
        "status": "complete",
        "created_at": created_at,
        "completed_at": iso_now(),
        "expires_at": (utc_now() + timedelta(seconds=JOB_TTL_SECONDS)).isoformat(),
        "rows_total": len(rows),
        "rows_processed": len(rows),
        "duration_ms": duration_ms,
        "summary": summary,
        "cost_estimate": {
            "monthly_volume_gb": default_volume,
            "cost_per_gb": DEFAULT_COST_PER_GB,
            **estimate,
        },
        "results": results,
    }


def analyze_log_file(filename: str, content: str, size_bytes: int | None = None) -> Dict[str, object]:
    encoded_size = len(content.encode("utf-8")) if size_bytes is None else int(size_bytes)
    rows = parse_log_content(filename, content, encoded_size)
    return build_job_from_rows(filename, rows, size_bytes=encoded_size)


def estimate_seconds(row_count: int) -> int:
    return max(2, int(math.ceil(row_count / 120)))


def filter_results(results: Sequence[Dict[str, object]], filter_key: str) -> List[Dict[str, object]]:
    normalized = (filter_key or "all").lower()
    if normalized in {"all", ""}:
        return list(results)
    if normalized in {"high", "high-value"}:
        return [row for row in results if row["classification"] == CATEGORY_HIGH]
    if normalized in {"low", "low-value"}:
        return [row for row in results if row["classification"] == CATEGORY_LOW]
    if normalized == "noise":
        return [row for row in results if row["classification"] == CATEGORY_NOISE]
    if normalized in {"clean", "noise-excluded"}:
        return [row for row in results if row["classification"] != CATEGORY_NOISE]
    raise LogReducerError("Unknown export filter.")


def result_to_export_row(result: Dict[str, object]) -> Dict[str, object]:
    original = result.get("original")
    row = dict(original) if isinstance(original, dict) else {"message": flatten_value(original)}
    row["classification"] = result["classification"]
    row["explanation"] = result["explanation"]
    row["confidence_score"] = result["confidence_score"]
    return row


def render_json_export(results: Sequence[Dict[str, object]]) -> str:
    export_rows = [result_to_export_row(result) for result in results]
    return json.dumps(export_rows, ensure_ascii=False, indent=2)


def render_csv_export(results: Sequence[Dict[str, object]]) -> str:
    export_rows = [result_to_export_row(result) for result in results]
    fieldnames: List[str] = []
    for row in export_rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)

    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fieldnames)
    writer.writeheader()
    for row in export_rows:
        writer.writerow({key: flatten_value(row.get(key, "")) for key in fieldnames})
    return stream.getvalue()


def render_export(results: Sequence[Dict[str, object]], file_format: str) -> Tuple[str, str]:
    normalized = (file_format or "csv").lower()
    if normalized == "json":
        return render_json_export(results), "application/json"
    if normalized == "csv":
        return render_csv_export(results), "text/csv"
    raise LogReducerError("Export format must be csv or json.")


def top_signals(results: Sequence[Dict[str, object]], limit: int = 5) -> List[Dict[str, object]]:
    counts: Dict[str, int] = {}
    for result in results:
        for signal in result.get("signals", []) if isinstance(result.get("signals"), list) else []:
            key = str(signal)
            counts[key] = counts.get(key, 0) + 1
    return [
        {"signal": signal, "count": count}
        for signal, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:limit]
    ]


def category_examples(results: Sequence[Dict[str, object]], category: str, limit: int = 3) -> List[Dict[str, object]]:
    examples: List[Dict[str, object]] = []
    for result in results:
        if result.get("classification") != category:
            continue
        examples.append(
            {
                "row_index": result.get("row_index"),
                "confidence_score": result.get("confidence_score"),
                "signals": result.get("signals", []),
                "explanation": result.get("explanation"),
            }
        )
        if len(examples) == limit:
            break
    return examples


def compact_report_context(
    job: Dict[str, Any],
    monthly_volume_gb: float,
    cost_per_gb: float,
) -> Dict[str, object]:
    summary = job.get("summary") if isinstance(job.get("summary"), dict) else summarize_results(job.get("results", []))
    results = job.get("results", []) if isinstance(job.get("results"), list) else []
    reducible_percentage = float(summary.get("reducible_percentage", 0)) if isinstance(summary, dict) else 0
    estimate = estimate_savings(monthly_volume_gb, cost_per_gb, reducible_percentage)

    return {
        "filename": job.get("filename", "uploaded-logs"),
        "rows_total": job.get("rows_total", len(results)),
        "summary": summary,
        "cost_inputs": {
            "monthly_volume_gb": monthly_volume_gb,
            "cost_per_gb": cost_per_gb,
        },
        "cost_estimate": estimate,
        "top_signals": top_signals(results),
        "examples": {
            CATEGORY_HIGH: category_examples(results, CATEGORY_HIGH),
            CATEGORY_LOW: category_examples(results, CATEGORY_LOW),
            CATEGORY_NOISE: category_examples(results, CATEGORY_NOISE),
        },
    }


def build_report_prompt(context: Dict[str, object]) -> str:
    return (
        "You are a senior security data pipeline engineer. Write a concise SIEM cost optimization report "
        "for a security engineering audience. Use only the provided classification summary and sanitized "
        "signals; do not invent vendors, incidents, or compliance claims.\n\n"
        "Return Markdown with these exact sections:\n"
        "## Executive Summary\n"
        "## Key Findings\n"
        "## SIEM Cost Impact\n"
        "## Recommended Routing Policy\n"
        "## Follow-Up Actions\n\n"
        "Keep it under 450 words, make recommendations concrete, and call out any uncertainty from sample size.\n\n"
        f"Analysis context JSON:\n{json.dumps(context, ensure_ascii=False, indent=2)}"
    )


def extract_gemini_text(response_payload: Dict[str, Any]) -> str:
    candidates = response_payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ReportGenerationError("Gemini returned no report candidates.")

    parts = candidates[0].get("content", {}).get("parts", [])
    text = "\n".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
    if not text:
        raise ReportGenerationError("Gemini returned an empty report.")
    return text


def generate_gemini_report(prompt: str, api_key: str, model: str = GEMINI_MODEL) -> str:
    url = GEMINI_ENDPOINT.format(model=model)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.25,
            "topP": 0.9,
            "maxOutputTokens": 1400,
        },
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            response_payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ReportGenerationError(f"Gemini API request failed with HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ReportGenerationError(f"Gemini API request failed: {exc}") from exc

    return extract_gemini_text(response_payload)


def fallback_report(context: Dict[str, object]) -> str:
    summary = context.get("summary") if isinstance(context.get("summary"), dict) else {}
    counts = summary.get("counts", {}) if isinstance(summary.get("counts"), dict) else {}
    estimate = context.get("cost_estimate") if isinstance(context.get("cost_estimate"), dict) else {}
    top = context.get("top_signals") if isinstance(context.get("top_signals"), list) else []
    top_signal_text = ", ".join(str(item.get("signal")) for item in top[:3] if isinstance(item, dict)) or "mixed signals"

    return (
        "## Executive Summary\n"
        f"The uploaded sample contains {context.get('rows_total', 0)} classified rows. "
        f"{summary.get('reducible_percentage', 0)}% were identified as Low-Value or Noise, making them candidates "
        "for lower-cost routing after validation.\n\n"
        "## Key Findings\n"
        f"- High-Value rows: {counts.get(CATEGORY_HIGH, 0)}\n"
        f"- Low-Value rows: {counts.get(CATEGORY_LOW, 0)}\n"
        f"- Noise rows: {counts.get(CATEGORY_NOISE, 0)}\n"
        f"- Common signals: {top_signal_text}\n\n"
        "## SIEM Cost Impact\n"
        f"At the configured volume and ingestion price, estimated annual savings are "
        f"${estimate.get('annual_savings', 0):,.2f}. Treat this as directional until tested against production volume.\n\n"
        "## Recommended Routing Policy\n"
        "Route High-Value rows to the SIEM, send Low-Value rows to searchable warm storage, and suppress or archive Noise rows.\n\n"
        "## Follow-Up Actions\n"
        "Validate the labels with a security engineer, expand the sample window, and convert repeated Noise signatures into explicit routing rules."
    )


def generate_report_for_job(
    job: Dict[str, Any],
    monthly_volume_gb: float,
    cost_per_gb: float,
    api_key: str | None = None,
) -> Dict[str, object]:
    context = compact_report_context(job, monthly_volume_gb, cost_per_gb)
    prompt = build_report_prompt(context)
    selected_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

    if not selected_key:
        return {
            "report": fallback_report(context),
            "source": "local-fallback",
            "model": None,
            "generated_at": iso_now(),
            "warning": "GEMINI_API_KEY is not configured, so a deterministic fallback report was generated.",
        }

    try:
        report = generate_gemini_report(prompt, selected_key)
    except ReportGenerationError as exc:
        return {
            "report": fallback_report(context),
            "source": "local-fallback",
            "model": None,
            "generated_at": iso_now(),
            "warning": str(exc),
        }

    return {
        "report": report,
        "source": "gemini",
        "model": GEMINI_MODEL,
        "generated_at": iso_now(),
    }
