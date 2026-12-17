"""Finding classifications (03 §3.8). The confirmed_defect gate lives in services/findings.py."""

from __future__ import annotations

from enum import Enum


class Classification(str, Enum):
    CONFIRMED_DEFECT = "confirmed_defect"
    SUSPECTED_DEFECT = "suspected_defect"
    ENVIRONMENTAL_ISSUE = "environmental_issue"
    TEST_INFRASTRUCTURE_FAILURE = "test_infrastructure_failure"
    INCONCLUSIVE = "inconclusive"


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"
