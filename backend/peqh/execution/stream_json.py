"""Tolerant NDJSON parsing for `puku-cli --output-format stream-json` (03 §3.4).

Unknown event types are preserved and counted, never dropped or fatal — schema
drift in a staging build must surface as a finding, not a crash.
Observed TTFT is derived from the first `stream_event` arrival (client-side;
an upper bound on server-side TTFT) and always labelled as such.
"""

from __future__ import annotations

import json
from typing import Any

KNOWN_EVENT_TYPES = {"system", "user", "assistant", "result", "stream_event", "control_request", "control_response"}


def parse_ndjson_lines(lines: list[str]) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    malformed = 0
    unknown_types: dict[str, int] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            malformed += 1
            continue
        if not isinstance(parsed, dict):
            malformed += 1
            continue
        events.append(parsed)
        event_type = str(parsed.get("type", "<missing>"))
        if event_type not in KNOWN_EVENT_TYPES:
            unknown_types[event_type] = unknown_types.get(event_type, 0) + 1
    return {"events": events, "malformed_lines": malformed, "unknown_event_types": unknown_types}


def terminal_result(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    for event in reversed(events):
        if event.get("type") == "result":
            return event
    return None


def ttft_ms_from_timed_lines(timed_lines: list[tuple[float, str]], start_mono: float) -> float | None:
    """First `stream_event` arrival relative to process start, in ms (client-side)."""
    for ts, line in timed_lines:
        try:
            parsed = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(parsed, dict) and parsed.get("type") == "stream_event":
            return (ts - start_mono) * 1000.0
    return None


def extract_result_metrics(result: dict[str, Any] | None) -> dict[str, Any]:
    """Pull token/cost/latency fields from a terminal result event, defensively."""
    if not result:
        return {}
    usage = result.get("usage") or {}
    model_usage = result.get("modelUsage") or {}
    first_model = next(iter(model_usage.values()), {}) if isinstance(model_usage, dict) else {}
    return {
        "duration_ms": result.get("duration_ms"),
        "duration_api_ms": result.get("duration_api_ms"),
        "num_turns": result.get("num_turns"),
        "stop_reason": result.get("stop_reason"),
        "error_subtype": result.get("subtype") if result.get("is_error") else None,
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cache_read_tokens": usage.get("cache_read_input_tokens"),
        "cache_creation_tokens": usage.get("cache_creation_input_tokens"),
        "cost_usd": result.get("total_cost_usd", first_model.get("costUSD")),
        "model_used": str(first_model.get("model", "")) or (next(iter(model_usage), None) if isinstance(model_usage, dict) else None),
        "context_window": first_model.get("contextWindow"),
        "max_output_tokens": first_model.get("maxOutputTokens"),
    }
