"""Findings service (03 §3.8).

Hard rule from the master prompt, enforced HERE (not just in the UI):
an AI-generated root cause can never become a confirmed_defect. The only code
path that sets classification=confirmed_defect requires a human `verified_by`.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from peqh.domain.finding import Classification
from peqh.errors import ValidationFailed
from peqh.storage.models import FindingRow, new_id, now


def assert_classification_allowed(classification: str, verified_by: str | None) -> None:
    if classification == Classification.CONFIRMED_DEFECT.value and not verified_by:
        raise ValidationFailed(
            "confirmed_defect requires a human verifier (verified_by). "
            "AI-generated analysis can only produce suspected_defect/inconclusive.",
            {"classification": classification},
        )


def next_finding_key(session: Session) -> str:
    from sqlalchemy import func, select

    count = session.scalar(select(func.count()).select_from(FindingRow)) or 0
    return f"F-{(count + 1):04d}"


def create_finding(
    session: Session,
    *,
    run_id: str,
    title: str,
    module: str = "",
    severity: str = "info",
    classification: str = Classification.INCONCLUSIVE.value,
    description: str = "",
    expected_behavior: str = "",
    actual_behavior: str = "",
    reproduction_steps: str = "",
    possible_root_cause: str = "",
    suggested_verification: str = "",
    is_security: bool = False,
    execution_id: str | None = None,
    verified_by: str | None = None,
) -> FindingRow:
    assert_classification_allowed(classification, verified_by)
    if classification not in {c.value for c in Classification}:
        raise ValidationFailed(f"invalid classification '{classification}'")
    finding = FindingRow(
        id=new_id(),
        finding_key=next_finding_key(session),
        run_id=run_id,
        execution_id=execution_id,
        module=module,
        severity=severity,
        classification=classification,
        title=title,
        description=description,
        expected_behavior=expected_behavior,
        actual_behavior=actual_behavior,
        reproduction_steps=reproduction_steps,
        possible_root_cause=possible_root_cause,
        suggested_verification=suggested_verification,
        verification_status="verified" if verified_by else "unverified",
        verified_by=verified_by,
        verified_at=now() if verified_by else None,
        is_security=is_security,
        updated_at=now(),
    )
    session.add(finding)
    session.flush()
    return finding
