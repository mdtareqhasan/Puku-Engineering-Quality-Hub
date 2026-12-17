"""Content-addressed evidence store (03 §3.7): evidence/<sha[:2]>/<sha256>.

Text artifacts are redacted (secrets + PII) BEFORE storage; the redaction count is
recorded on the artifact row. Reads resolve through this store only — a user-supplied
path is never joined onto a directory.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from peqh.evaluation.redaction import redact_text
from peqh.errors import NotFound


@dataclass
class StoredArtifact:
    sha256: str
    rel_path: str
    size_bytes: int
    redacted: bool
    redaction_count: int


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def put(
        self,
        content: str | bytes,
        *,
        content_type: str = "text/plain",
        extra_secrets: list[str] | tuple[str, ...] = (),
        redact: bool = True,
    ) -> StoredArtifact:
        redaction_count = 0
        if isinstance(content, str):
            text = content
            if redact:
                text, redaction_count = redact_text(text, extra_secrets)
            raw = text.encode("utf-8")
        else:
            raw = content
            if redact:
                try:
                    decoded = raw.decode("utf-8")
                except UnicodeDecodeError:
                    decoded = None
                if decoded is not None:
                    text, redaction_count = redact_text(decoded, extra_secrets)
                    raw = text.encode("utf-8")
        sha256 = hashlib.sha256(raw).hexdigest()
        rel_path = f"{sha256[:2]}/{sha256}"
        dest = self.root / rel_path
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(raw)
            os.replace(tmp, dest)
        return StoredArtifact(
            sha256=sha256,
            rel_path=rel_path,
            size_bytes=len(raw),
            redacted=redaction_count > 0,
            redaction_count=redaction_count,
        )

    def read(self, rel_path: str) -> bytes:
        candidate = (self.root / rel_path).resolve()
        if not candidate.is_relative_to(self.root.resolve()):
            raise NotFound("Artifact path escapes the evidence store", {"path": rel_path})
        if not candidate.exists():
            raise NotFound("Artifact not found", {"path": rel_path})
        return candidate.read_bytes()

    def absolute_path(self, rel_path: str) -> Path:
        candidate = (self.root / rel_path).resolve()
        if not candidate.is_relative_to(self.root.resolve()):
            raise NotFound("Artifact path escapes the evidence store", {"path": rel_path})
        return candidate
