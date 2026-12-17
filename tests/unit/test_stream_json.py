import json

from peqh.execution.stream_json import (
    extract_result_metrics,
    parse_ndjson_lines,
    terminal_result,
    ttft_ms_from_timed_lines,
)


def _event(payload: dict) -> str:
    return json.dumps(payload)


def test_parse_counts_unknown_and_malformed():
    lines = [
        _event({"type": "system", "subtype": "init", "model": "puku-ai-2.7"}),
        _event({"type": "stream_event", "event": {"type": "content_block_delta"}}),
        _event({"type": "assistant", "message": {"content": []}}),
        _event({"type": "brand_new_event", "data": 1}),
        "not json at all",
        "",
        _event({"type": "result", "subtype": "success", "total_cost_usd": 0.003}),
    ]
    parsed = parse_ndjson_lines(lines)
    assert len(parsed["events"]) == 5
    assert parsed["malformed_lines"] == 1
    assert parsed["unknown_event_types"] == {"brand_new_event": 1}
    result = terminal_result(parsed["events"])
    assert result is not None
    assert result["total_cost_usd"] == 0.003


def test_ttft_from_first_stream_event():
    start = 1000.0
    timed = [
        (1000.10, _event({"type": "system"})),
        (1000.45, _event({"type": "stream_event"})),
        (1000.90, _event({"type": "stream_event"})),
    ]
    ttft = ttft_ms_from_timed_lines(timed, start)
    assert ttft is not None
    assert abs(ttft - 450.0) < 1.0


def test_extract_result_metrics():
    result = {
        "type": "result",
        "subtype": "success",
        "duration_ms": 1200,
        "duration_api_ms": 900,
        "num_turns": 2,
        "stop_reason": "end_turn",
        "total_cost_usd": 0.111,
        "usage": {"input_tokens": 22112, "output_tokens": 20, "cache_read_input_tokens": 512, "cache_creation_input_tokens": 0},
        "modelUsage": {"puku-ai-2.7": {"inputTokens": 22112, "outputTokens": 20, "costUSD": 0.111, "contextWindow": 200000, "maxOutputTokens": 8192}},
    }
    metrics = extract_result_metrics(result)
    assert metrics["input_tokens"] == 22112
    assert metrics["cost_usd"] == 0.111
    assert metrics["model_used"] == "puku-ai-2.7"
    assert metrics["context_window"] == 200000
    assert metrics["error_subtype"] is None
