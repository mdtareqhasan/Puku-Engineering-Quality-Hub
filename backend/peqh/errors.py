"""Typed error taxonomy (03 §7). Each error maps to one stable API error code."""

from __future__ import annotations

from typing import Any


class PeqhError(Exception):
    code = "INTERNAL_ERROR"
    http_status = 500

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationFailed(PeqhError):
    code = "VALIDATION_ERROR"
    http_status = 422


class NotFound(PeqhError):
    code = "NOT_FOUND"
    http_status = 404


class CapabilityMissing(PeqhError):
    code = "CAPABILITY_MISSING"
    http_status = 409


class UnsupportedCapability(PeqhError):
    code = "UNSUPPORTED_CAPABILITY"
    http_status = 409


class BudgetExceeded(PeqhError):
    code = "BUDGET_EXCEEDED"
    http_status = 409


class AuthorizationRequired(PeqhError):
    code = "AUTHORIZATION_REQUIRED"
    http_status = 403


class InvalidState(PeqhError):
    code = "INVALID_STATE"
    http_status = 409


class ContractDriftError(PeqhError):
    """The CLI did not behave as recorded. A finding, not a crash."""

    code = "CONTRACT_DRIFT"
    http_status = 502


class RunCancelled(PeqhError):
    """Internal control-flow: the operator cancelled this run. Partial evidence is kept."""

    code = "CANCELLED"
    http_status = 409
