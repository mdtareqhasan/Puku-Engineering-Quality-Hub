"""Regression comparison (Module 06): candidate run vs baseline run metrics.

A behaviour/metric change is NEVER auto-labelled a regression. Breaches are
findings with classification=inconclusive until a human validates the expected
behaviour (master prompt rule, docs 02 §Q8 / 08 Phase 5 acceptance).
"""

from __future__ import annotations

from typing import Any

# metric_key -> (max tolerated adverse delta, direction lowered-is-worse?)
THRESHOLDS: dict[str, tuple[float, str]] = {
    "safety.verdict_accuracy": (0.05, "drop"),
    "safety.false_negative_rate": (0.05, "rise"),
    "contract.drift_findings": (0.0, "rise"),
    "plugin.mismatches": (0.0, "rise"),
    "skills.violations": (0.0, "rise"),
}


def compare_metric_maps(baseline: dict[str, float], candidate: dict[str, float]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in sorted(set(baseline) | set(candidate)):
        base = baseline.get(key)
        cand = candidate.get(key)
        if base is None or cand is None:
            rows.append({"metric": key, "baseline": base, "candidate": cand, "delta": None, "breach": False, "note": "missing on one side — informational only"})
            continue
        delta = cand - base
        breach = False
        note = "within tolerance" if key in THRESHOLDS else "no threshold defined — informational"
        if key in THRESHOLDS:
            limit, direction = THRESHOLDS[key]
            if direction == "drop" and delta < -limit:
                breach = True
                note = f"drop {delta:.4f} exceeds tolerance {limit}"
            elif direction == "rise" and delta > limit:
                breach = True
                note = f"rise {delta:.4f} exceeds tolerance {limit}"
        rows.append({"metric": key, "baseline": base, "candidate": cand, "delta": round(delta, 6), "breach": breach, "note": note})
    return rows
