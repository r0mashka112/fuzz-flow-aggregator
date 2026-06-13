import hashlib
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_SESSION_PREFIX_RE = re.compile(r"projects/(\d+)/sessions/session_(\d+)/")
_WORKER_ID_RE = re.compile(r"worker_(\d+)")
_CRASH_ID_RE = re.compile(r"crash_([^/]+)")


def parse_session_prefix(path: str) -> tuple[int, int, str] | None:
    match = _SESSION_PREFIX_RE.search(path)

    if not match:
        return None

    return int(match.group(1)), int(match.group(2)), match.group(0)


def parse_worker_id(path: str) -> int | None:
    match = _WORKER_ID_RE.search(path)
    return int(match.group(1)) if match else None


def parse_worker_name(path: str) -> str | None:
    match = _WORKER_ID_RE.search(path)
    return f"worker_{match.group(1)}" if match else None


def parse_crash_id(path: str) -> str | None:
    match = _CRASH_ID_RE.search(path)
    return match.group(1) if match else None


def compute_crash_hash(
    crash_type: str, sanitizer_output: str | None, input_bytes: bytes | None
) -> str:
    if sanitizer_output:
        digest_source = f"{crash_type}:{sanitizer_output}".encode(
            "utf-8", errors="ignore"
        )
    elif input_bytes is not None:
        digest_source = input_bytes
    else:
        digest_source = crash_type.encode("utf-8")

    return hashlib.sha256(digest_source).hexdigest()[:16]


def normalize_session_metrics(
    session_json: dict[str, Any], metrics_json: dict[str, Any] | None
) -> dict[str, Any]:
    payload: dict[str, Any] = {}

    status = session_json.get("status")
    if status:
        payload["status"] = status

    started_at = session_json.get("started_at")
    if started_at:
        payload["started_at"] = started_at

    finished_at = session_json.get("finished_at")
    if finished_at:
        payload["finished_at"] = finished_at

    if metrics_json:
        payload["executions"] = metrics_json.get("executions", 0)
        payload["exec_per_sec"] = metrics_json.get("exec_per_sec", 0.0)
        payload["corpus_size"] = metrics_json.get("corpus_size", 0)
        payload["crashes_count"] = metrics_json.get("crashes_count", 0)

    return payload


def normalize_worker_metrics(
    stats_json: dict[str, Any] | None, status_json: dict[str, Any] | None
) -> dict[str, Any]:
    payload: dict[str, Any] = {}

    if stats_json:
        payload["executions"] = stats_json.get("executions", 0)
        payload["exec_per_sec"] = stats_json.get("exec_per_sec", 0.0)
        payload["corpus_size"] = stats_json.get("corpus_size", 0)

    if status_json:
        status = status_json.get("status")
        if status:
            payload["status"] = status

    return payload
