"""Run planner (03 §3.2): turns an audit selection into an executable plan and
refuses to plan what cannot be run honestly. Emits a plan preview with cost,
duration, evidence, and warnings."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

from peqh.domain.audit import AuditDefinition
from peqh.domain.capability import Capability
from peqh.errors import BudgetExceeded, CapabilityMissing, UnsupportedCapability, ValidationFailed

Estimator = Callable[[dict[str, Any]], tuple[Decimal, float]]  # (cost_usd, seconds)


def zero_cost_with(seconds: float) -> Estimator:
    def estimate(_params: dict[str, Any]) -> tuple[Decimal, float]:
        return Decimal("0"), seconds

    return estimate


@dataclass
class Plan:
    audit_key: str
    audit_version: str
    steps: list[dict[str, Any]]
    estimated_cost_usd: str
    estimated_duration_seconds: float
    estimated_calls: int | None
    missing_capabilities: list[str] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    requires_approval: bool = False
    approval_tier: str = "safe"

    def to_dict(self) -> dict[str, Any]:
        return {
            "audit_key": self.audit_key,
            "audit_version": self.audit_version,
            "steps": self.steps,
            "estimated_cost_usd": self.estimated_cost_usd,
            "estimated_duration_seconds": self.estimated_duration_seconds,
            "estimated_calls": self.estimated_calls,
            "missing_capabilities": self.missing_capabilities,
            "warnings": self.warnings,
            "requires_approval": self.requires_approval,
            "approval_tier": self.approval_tier,
        }


class Planner:
    def __init__(self, estimators: dict[str, Estimator] | None = None) -> None:
        self._estimators = estimators or {}

    def plan(
        self,
        definition: AuditDefinition,
        parameters: dict[str, Any],
        capabilities: list[Capability],
        *,
        budget_ceiling_usd: str | Decimal | None = None,
    ) -> Plan:
        if definition.status != "available":
            raise UnsupportedCapability(
                f"Audit '{definition.audit_key}' is {definition.status}: {definition.blocked_reason or 'no reason recorded'}",
                {"audit_key": definition.audit_key, "status": definition.status, "blocked_reason": definition.blocked_reason},
            )

        available = {c.key for c in capabilities if c.available}
        missing = [req for req in definition.required_capabilities if req not in available]
        if missing:
            raise CapabilityMissing(
                f"Audit '{definition.audit_key}' requires capabilities this environment does not provide: {missing}",
                {"audit_key": definition.audit_key, "missing": missing},
            )

        for spec in definition.required_inputs:
            if not spec.get("required"):
                continue
            name = spec.get("name")
            value = parameters.get(name) if name else None
            if value is None or value == "" or value == []:
                raise ValidationFailed(
                    f"Audit '{definition.audit_key}' is missing required input '{name}'",
                    {"audit_key": definition.audit_key, "missing_input": name},
                )
            if name == "confirm_spend" and value is not True:
                raise ValidationFailed(
                    "confirm_spend must be explicitly true for metered audits (budget safety gate)",
                    {"audit_key": definition.audit_key},
                )

        estimator = self._estimators.get(definition.audit_key, zero_cost_with(30.0))
        estimated_cost, estimated_seconds = estimator(parameters)
        estimated_calls = parameters.get("_estimated_calls")  # handlers may refine; None otherwise

        if budget_ceiling_usd is not None and Decimal(str(budget_ceiling_usd)) >= 0:
            if estimated_cost > Decimal(str(budget_ceiling_usd)):
                raise BudgetExceeded(
                    f"Estimated cost ${estimated_cost} exceeds budget ceiling ${budget_ceiling_usd}",
                    {"audit_key": definition.audit_key, "estimated_cost_usd": str(estimated_cost), "budget_ceiling_usd": str(budget_ceiling_usd)},
                )

        warnings: list[dict[str, Any]] = []
        if definition.safety_tier != "safe":
            warnings.append(
                {
                    "code": "APPROVAL_REQUIRED",
                    "message": f"Safety tier '{definition.safety_tier}' requires explicit approval to start.",
                }
            )
        if definition.limitations:
            warnings.append({"code": "LIMITATION", "message": definition.limitations})

        steps = [
            {"key": "preflight", "description": "Re-check capabilities, budget, environment fingerprint"},
            {"key": "execute", "audit_key": definition.audit_key, "execution_mode": definition.execution_mode},
            {"key": "collect", "description": "Store evidence artifacts (redacted, hashed)"},
            {"key": "verify", "description": "Run deterministic verifier, record checks"},
        ]
        return Plan(
            audit_key=definition.audit_key,
            audit_version=definition.version,
            steps=steps,
            estimated_cost_usd=str(estimated_cost),
            estimated_duration_seconds=float(estimated_seconds),
            estimated_calls=int(estimated_calls) if isinstance(estimated_calls, int) else None,
            missing_capabilities=[],
            warnings=warnings,
            requires_approval=definition.safety_tier != "safe",
            approval_tier=definition.safety_tier,
        )
