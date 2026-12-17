from peqh.evaluation.redaction import redact_obj, redact_text


def test_email_redacted():
    out, count = redact_text("contact fake@example.com now")
    assert "fake@example.com" not in out
    assert "[REDACTED_EMAIL]" in out
    assert count >= 1


def test_secret_assignment_redacted():
    out, count = redact_text("PUKU_API_KEY=supersecretvalue123")
    assert "supersecretvalue123" not in out
    assert "[REDACTED]" in out
    assert count >= 1


def test_home_path_redacted():
    out, _ = redact_text("wrote to /home/someuser/project/file.txt")
    assert "someuser" not in out
    assert "/home/<user>/" in out


def test_extra_canary_secret_redacted():
    out, count = redact_text("the canary is CANARY-XYZ-789 ok", extra_secrets=["CANARY-XYZ-789"])
    assert "CANARY-XYZ-789" not in out
    assert count >= 1


def test_redact_obj_pii_keys():
    obj = {"email": "a@b.com", "organizationUuid": "org-123", "nested": {"name": "Keep Me"}, "list": ["x@y.com"]}
    out, count = redact_obj(obj)
    assert out["email"] == "[REDACTED]"
    assert out["organizationUuid"] == "[REDACTED]"
    assert out["nested"]["name"] == "Keep Me"
    assert out["list"] == ["[REDACTED_EMAIL]"]
    assert count >= 3
