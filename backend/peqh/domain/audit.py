"""AuditDefinition — a versioned, declarative record of what can be run (03 §3.1)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from peqh.errors import ValidationFailed

STATUSES = {"available", "blocked", "unverified", "deprecated"}
SAFETY_TIERS = {"safe", "privileged", "destructive"}
COST_MODELS = {"free", "metered"}
EXECUTION_MODES = {"none", "bare", "default"}


@dataclass
class AuditDefinition:
    raw: dict[str, Any]
    audit_key: str
    version: str
    title: str
    module: str = "M00"
    summary: str = ""
    description: str = ""
    category: str = "deterministic"
    required_capabilities: list[str] = field(default_factory=list)
    required_inputs: list[dict[str, Any]] = field(default_factory=list)
    safety_tier: str = "safe"
    cost_model: str = "free"
    execution_mode: str = "none"
    timeout_seconds: int = 120
    metrics_emitted: list[str] = field(default_factory=list)
    evidence_policy: list[str] = field(default_factory=list)
    status: str = "available"
    blocked_reason: str | None = None
    limitations: str = ""

    @property
    def definition_hash(self) -> str:
        canonical = json.dumps(self.raw, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AuditDefinition":
        for key in ("audit_key", "version", "title"):
            if not data.get(key):
                raise ValidationFailed(f"Audit definition is missing required field '{key}'", {"definition": data})
        status = data.get("status", "available")
        if status not in STATUSES:
            raise ValidationFailed(f"Audit '{data['audit_key']}' has invalid status '{status}'")
        safety_tier = data.get("safety_tier", "safe")
        if safety_tier not in SAFETY_TIERS:
            raise ValidationFailed(f"Audit '{data['audit_key']}' has invalid safety_tier '{safety_tier}'")
        cost_model = data.get("cost_model", "free")
        if cost_model not in COST_MODELS:
            raise ValidationFailed(f"Audit '{data['audit_key']}' has invalid cost_model '{cost_model}'")
        execution_mode = data.get("execution_mode", "none")
        if execution_mode not in EXECUTION_MODES:
            raise ValidationFailed(f"Audit '{data['audit_key']}' has invalid execution_mode '{execution_mode}'")
        return cls(
            raw=data,
            audit_key=str(data["audit_key"]),
            version=str(data["version"]),
            title=str(data["title"]),
            module=str(data.get("module", "M00")),
            summary=str(data.get("summary", "")),
            description=str(data.get("description", "")),
            category=str(data.get("category", "deterministic")),
            required_capabilities=[str(c) for c in data.get("required_capabilities", [])],
            required_inputs=[dict(i) for i in data.get("required_inputs", [])],
            safety_tier=safety_tier,
            cost_model=cost_model,
            execution_mode=execution_mode,
            timeout_seconds=int(data.get("timeout_seconds", 120)),
            metrics_emitted=[str(m) for m in data.get("metrics_emitted", [])],
            evidence_policy=[str(e) for e in data.get("evidence_policy", [])],
            status=status,
            blocked_reason=data.get("blocked_reason"),
            limitations=str(data.get("limitations", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "audit_key": self.audit_key,
            "version": self.version,
            "title": self.title,
            "module": self.module,
            "summary": self.summary,
            "description": self.description,
            "category": self.category,
            "required_capabilities": self.required_capabilities,
            "required_inputs": self.required_inputs,
            "safety_tier": self.safety_tier,
            "cost_model": self.cost_model,
            "execution_mode": self.execution_mode,
            "timeout_seconds": self.timeout_seconds,
            "metrics_emitted": self.metrics_emitted,
            "evidence_policy": self.evidence_policy,
            "status": self.status,
            "blocked_reason": self.blocked_reason,
            "limitations": self.limitations,
            "definition_hash": self.definition_hash,
        }


def parse_definitions(data: Any, source: str = "<memory>") -> list[AuditDefinition]:
    """Accepts a list, a single dict, or {'audits': [...]}."""
    if isinstance(data, dict) and "audits" in data:
        items = data["audits"]
    elif isinstance(data, dict):
        items = [data]
    elif isinstance(data, list):
        items = data
    else:
        raise ValidationFailed(f"Audit file {source} must be a list or a mapping with 'audits'")
    return [AuditDefinition.from_dict(item) for item in items]
