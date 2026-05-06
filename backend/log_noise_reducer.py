from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import ssl
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Sequence, Tuple
from xml.etree import ElementTree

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


class GeminiClassificationError(RuntimeError):
    """Raised when a Gemini classification request fails."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat()


def normalize_filename(filename: str) -> str:
    return (filename or "uploaded-logs").strip() or "uploaded-logs"


def detect_format(filename: str, content: str | bytes) -> str:
    lowered = normalize_filename(filename).lower()
    if lowered.endswith(".csv"):
        return "csv"
    if lowered.endswith(".json"):
        return "json"
    if lowered.endswith(".xlsx"):
        return "xlsx"

    if isinstance(content, bytes):
        if content.startswith(b"PK"):
            return "xlsx"
        raise LogReducerError("Upload a CSV, JSON, or XLSX log file.")

    stripped = content.lstrip()
    if stripped.startswith("[") or stripped.startswith("{"):
        return "json"
    if "," in content.splitlines()[0:1][0]:
        return "csv"
    raise LogReducerError("Upload a CSV, JSON, or XLSX log file.")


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


def coerce_text_content(content: str | bytes) -> str:
    if isinstance(content, bytes):
        return content.decode("utf-8", errors="replace")
    return content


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


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def column_index(cell_ref: str) -> int:
    letters = "".join(char for char in cell_ref if char.isalpha()).upper()
    index = 0
    for char in letters:
        index = index * 26 + (ord(char) - ord("A") + 1)
    return max(index - 1, 0)


def child_text(element: ElementTree.Element, child_name: str) -> str:
    for child in element.iter():
        if local_name(child.tag) == child_name and child.text:
            return child.text
    return ""


def read_shared_strings(workbook: zipfile.ZipFile) -> List[str]:
    try:
        raw = workbook.read("xl/sharedStrings.xml")
    except KeyError:
        return []

    root = ElementTree.fromstring(raw)
    strings: List[str] = []
    for item in root:
        if local_name(item.tag) != "si":
            continue
        values = [node.text or "" for node in item.iter() if local_name(node.tag) == "t"]
        strings.append("".join(values))
    return strings


def cell_value(cell: ElementTree.Element, shared_strings: Sequence[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    if cell_type == "inlineStr":
        return child_text(cell, "t")

    value = child_text(cell, "v")
    if cell_type == "s":
        try:
            return shared_strings[int(value)]
        except (ValueError, IndexError):
            return value
    if cell_type == "b":
        return "true" if value == "1" else "false"
    return value


def dedupe_headers(headers: Sequence[str]) -> List[str]:
    seen: Dict[str, int] = {}
    normalized: List[str] = []
    for index, header in enumerate(headers):
        base = (header or f"column_{index + 1}").strip() or f"column_{index + 1}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        normalized.append(base if count == 1 else f"{base}_{count}")
    return normalized


def parse_xlsx(content: bytes) -> List[Dict[str, str]]:
    try:
        workbook = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise LogReducerError("The XLSX file could not be opened.") from exc

    with workbook:
        shared_strings = read_shared_strings(workbook)
        try:
            sheet_xml = workbook.read("xl/worksheets/sheet1.xml")
        except KeyError as exc:
            raise LogReducerError("The XLSX file does not contain a first worksheet.") from exc

    root = ElementTree.fromstring(sheet_xml)
    raw_rows: List[List[str]] = []
    for row in root.iter():
        if local_name(row.tag) != "row":
            continue
        values: Dict[int, str] = {}
        for cell in row:
            if local_name(cell.tag) != "c":
                continue
            ref = cell.attrib.get("r", "")
            values[column_index(ref)] = cell_value(cell, shared_strings)
        if values:
            width = max(values) + 1
            raw_rows.append([values.get(index, "") for index in range(width)])

    if not raw_rows:
        raise LogReducerError("No log rows were found in the XLSX file.")

    headers = dedupe_headers(raw_rows[0])
    rows: List[Dict[str, str]] = []
    for index, raw_row in enumerate(raw_rows[1:]):
        if index >= MAX_ROWS:
            raise LogReducerError(f"Files are limited to {MAX_ROWS:,} rows.")
        row = {headers[column]: flatten_value(value) for column, value in enumerate(raw_row) if column < len(headers)}
        if any(row.values()):
            rows.append(row)

    if not rows:
        raise LogReducerError("No log rows were found after the XLSX header row.")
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


def parse_log_content(filename: str, content: str | bytes, size_bytes: int | None = None) -> List[Dict[str, str]]:
    if content is None or not content:
        raise LogReducerError("The uploaded file is empty.")

    encoded_size = len(content if isinstance(content, bytes) else content.encode("utf-8")) if size_bytes is None else int(size_bytes)
    ensure_size_limit(encoded_size)

    file_format = detect_format(filename, content)
    if file_format == "xlsx":
        if not isinstance(content, bytes):
            raise LogReducerError("XLSX uploads must be sent as binary content.")
        return parse_xlsx(content)
    text_content = coerce_text_content(content)
    return parse_csv(text_content) if file_format == "csv" else parse_json(text_content)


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
        "source": "local-fallback",
    }


def gemini_api_key() -> str | None:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")


def build_classification_prompt(rows: Sequence[Dict[str, object]]) -> str:
    return (
        "You are a security data pipeline engineer classifying logs before SIEM ingestion.\n"
        "Classify each row into exactly one category: High-Value, Low-Value, or Noise.\n\n"
        "Definitions:\n"
        "- High-Value: security-relevant, threat indicators, auth events, access failures, malware, suspicious process activity, severe errors.\n"
        "- Low-Value: useful operational telemetry but not directly security-critical.\n"
        "- Noise: heartbeats, health checks, debug/trace logs, routine polling, repetitive success telemetry.\n\n"
        "Return ONLY valid JSON as an array. Each item must be:\n"
        "{\"row_index\": number, \"classification\": \"High-Value|Low-Value|Noise\", "
        "\"explanation\": \"1-2 concise sentences\", \"confidence_score\": number from 0 to 1, "
        "\"signals\": [\"short signal labels\"]}\n"
        "Do not include markdown. Do not copy raw logs into the response. Preserve every input row_index exactly once.\n\n"
        f"Rows to classify:\n{json.dumps(rows, ensure_ascii=False, indent=2)}"
    )


def extract_json_array(text: str) -> List[Dict[str, object]]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start == -1 or end == -1 or end <= start:
        raise GeminiClassificationError("Gemini response did not contain a JSON array.")

    payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, list):
        raise GeminiClassificationError("Gemini response was not a JSON array.")
    return [item for item in payload if isinstance(item, dict)]


def gemini_generate_text(prompt: str, api_key: str, model: str = GEMINI_MODEL) -> str:
    url = GEMINI_ENDPOINT.format(model=model)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.15,
            "topP": 0.85,
            "maxOutputTokens": 5000,
            "responseMimeType": "application/json",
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
        try:
            import certifi  # type: ignore[import-not-found]

            ssl_context = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ssl_context = ssl.create_default_context()

        with urllib.request.urlopen(request, timeout=35, context=ssl_context) as response:
            response_payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise GeminiClassificationError(f"Gemini API request failed with HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise GeminiClassificationError(f"Gemini API request failed: {exc}") from exc

    candidates = response_payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise GeminiClassificationError("Gemini returned no candidates.")

    parts = candidates[0].get("content", {}).get("parts", [])
    text = "\n".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
    if not text:
        raise GeminiClassificationError("Gemini returned an empty response.")
    return text


def normalize_category(value: object) -> str:
    normalized = str(value or "").strip().lower().replace("_", "-")
    if normalized in {"high", "high-value", "high value", "highvalue"}:
        return CATEGORY_HIGH
    if normalized in {"low", "low-value", "low value", "lowvalue"}:
        return CATEGORY_LOW
    if normalized in {"noise", "noisy"}:
        return CATEGORY_NOISE
    raise GeminiClassificationError(f"Unknown Gemini classification: {value}")


def normalize_confidence(value: object) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        confidence = 0.68
    return round(min(0.99, max(0.01, confidence)), 2)


def normalize_ai_result(
    item: Dict[str, object],
    original_rows: Dict[int, Dict[str, str]],
) -> Dict[str, object]:
    row_index = int(item.get("row_index", -1))
    if row_index not in original_rows:
        raise GeminiClassificationError(f"Gemini returned an unknown row_index: {row_index}")

    explanation = str(item.get("explanation", "")).strip()
    signals = item.get("signals", [])
    if not isinstance(signals, list):
        signals = [str(signals)]

    return {
        "row_index": row_index,
        "classification": normalize_category(item.get("classification")),
        "explanation": explanation or "Gemini classified this row based on the available log fields.",
        "confidence_score": normalize_confidence(item.get("confidence_score")),
        "signals": unique_signals([str(signal) for signal in signals if str(signal).strip()]),
        "original": original_rows[row_index],
        "source": "gemini",
    }


def classify_batch_with_gemini(
    batch: Sequence[Dict[str, str]],
    start_index: int,
    api_key: str,
) -> List[Dict[str, object]]:
    indexed_rows = [{"row_index": start_index + offset, "log": row} for offset, row in enumerate(batch)]
    prompt = build_classification_prompt(indexed_rows)
    response_text = gemini_generate_text(prompt, api_key)
    response_items = extract_json_array(response_text)
    original_rows = {start_index + offset: row for offset, row in enumerate(batch)}
    normalized = [normalize_ai_result(item, original_rows) for item in response_items]

    returned_indexes = {int(item["row_index"]) for item in normalized}
    missing_indexes = [index for index in original_rows if index not in returned_indexes]
    for index in missing_indexes:
        normalized.append(classify_row(original_rows[index], index))

    return sorted(normalized, key=lambda item: int(item["row_index"]))


def classify_rows(
    rows: Sequence[Dict[str, str]],
    on_progress: Callable[[int], None] | None = None,
) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    selected_key = gemini_api_key()
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        if selected_key:
            try:
                results.extend(classify_batch_with_gemini(batch, start, selected_key))
            except GeminiClassificationError:
                for offset, row in enumerate(batch):
                    results.append(classify_row(row, start + offset))
        else:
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
    sources = {str(result.get("source", "local-fallback")) for result in results}
    classifier_source = "gemini" if sources == {"gemini"} else "mixed" if "gemini" in sources else "local-fallback"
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
        "classifier_source": classifier_source,
        "classifier_model": GEMINI_MODEL if "gemini" in sources else None,
        "summary": summary,
        "cost_estimate": {
            "monthly_volume_gb": default_volume,
            "cost_per_gb": DEFAULT_COST_PER_GB,
            **estimate,
        },
        "results": results,
    }


def analyze_log_file(filename: str, content: str | bytes, size_bytes: int | None = None) -> Dict[str, object]:
    encoded_size = len(content if isinstance(content, bytes) else content.encode("utf-8")) if size_bytes is None else int(size_bytes)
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
