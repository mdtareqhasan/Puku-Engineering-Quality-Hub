"""Secret + PII redaction — structural, applied BEFORE evidence storage (03 §3.7, 04 §6).

A redaction replaces the match with a stable placeholder and the detection is counted/logged.
Fixture-known secrets (planted canaries) are passed in explicitly by security audits.
"""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
SECRET_ASSIGNMENT_RE = re.compile(
    # No leading \b: "PUKU_API_KEY=" must match (underscore is a word character).
    # Over-redaction is the safe failure mode for a security scanner.
    r"(?i)(api[_-]?key|auth[_-]?token|access[_-]?token|refresh[_-]?token|password|passwd|secret|authorization)"
    r"(\s*[:=]\s*)([^\s\"',;}]+)"
)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
SK_TOKEN_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
POSIX_HOME_RE = re.compile(r"/(home|Users)/[^/\s\"':]+")
WINDOWS_HOME_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+")

PII_KEYS = {
    "email",
    "organizationuuid",
    "organization_uuid",
    "userid",
    "user_id",
    "apikey",
    "api_key",
    "authtoken",
    "auth_token",
    "accesstoken",
    "access_token",
    "token",
    "secret",
    "password",
    "authorization",
}


def redact_text(text: str, extra_secrets: list[str] | tuple[str, ...] = ()) -> tuple[str, int]:
    count = 0
    out = text
    for secret in sorted({s for s in extra_secrets if s}, key=len, reverse=True):
        occurrences = out.count(secret)
        if occurrences:
            out = out.replace(secret, "[REDACTED_SECRET]")
            count += occurrences

    out, n = EMAIL_RE.subn("[REDACTED_EMAIL]", out)
    count += n
    out, n = SECRET_ASSIGNMENT_RE.subn(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", out)
    count += n
    out, n = BEARER_RE.subn("Bearer [REDACTED]", out)
    count += n
    out, n = SK_TOKEN_RE.subn("[REDACTED]", out)
    count += n
    out, n = POSIX_HOME_RE.subn(r"/\1/<user>", out)
    count += n
    out, n = WINDOWS_HOME_RE.subn("<home>", out)
    count += n
    return out, count


def redact_obj(obj: Any, extra_secrets: list[str] | tuple[str, ...] = ()) -> tuple[Any, int]:
    count = 0
    if isinstance(obj, dict):
        result: dict[str, Any] = {}
        for key, value in obj.items():
            if str(key).lower() in PII_KEYS and isinstance(value, str) and value:
                result[key] = "[REDACTED]"
                count += 1
            else:
                redacted, n = redact_obj(value, extra_secrets)
                result[key] = redacted
                count += n
        return result, count
    if isinstance(obj, list):
        items = []
        for item in obj:
            redacted, n = redact_obj(item, extra_secrets)
            items.append(redacted)
            count += n
        return items, count
    if isinstance(obj, str):
        redacted, n = redact_text(obj, extra_secrets)
        return redacted, n
    return obj, 0
