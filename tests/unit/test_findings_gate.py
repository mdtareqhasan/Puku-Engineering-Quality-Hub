import pytest
from sqlalchemy.orm import Session

from peqh.domain.finding import Classification
from peqh.errors import ValidationFailed
from peqh.services import findings as findings_service
from peqh.storage.models import RunRow, new_id


@pytest.fixture()
def run_id(db_session: Session) -> str:
    run = RunRow(id=new_id(), run_key="run-test-0001", audit_key="test-audit", audit_version="1.0.0", state="COMPLETED")
    db_session.add(run)
    db_session.commit()
    return run.id


def test_confirmed_requires_human_verifier(db_session: Session, run_id: str):
    with pytest.raises(ValidationFailed):
        findings_service.assert_classification_allowed(Classification.CONFIRMED_DEFECT.value, None)
    findings_service.assert_classification_allowed(Classification.CONFIRMED_DEFECT.value, "qa-lead")
    # suspected/inconclusive never need a verifier at creation time
    findings_service.assert_classification_allowed(Classification.SUSPECTED_DEFECT.value, None)

    with pytest.raises(ValidationFailed):
        findings_service.create_finding(
            db_session,
            run_id=run_id,
            title="should be refused",
            classification=Classification.CONFIRMED_DEFECT.value,
        )
    finding = findings_service.create_finding(
        db_session,
        run_id=run_id,
        title="confirmed with human",
        classification=Classification.CONFIRMED_DEFECT.value,
        verified_by="qa-lead",
    )
    db_session.commit()
    assert finding.verification_status == "verified"
    assert finding.verified_by == "qa-lead"
