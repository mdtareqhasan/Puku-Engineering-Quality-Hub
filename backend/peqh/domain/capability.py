"""Capability keys + resolved capability matrix entries (02 §10, 05 §2.1)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Capability:
    key: str
    available: bool
    source: str  # probe | declared | blocked | unverifiable
    detail: str = ""
    reason: str = ""

    def to_dict(self) -> dict:
        out = {"key": self.key, "available": self.available, "source": self.source}
        if self.detail:
            out["detail"] = self.detail
        if self.reason:
            out["reason"] = self.reason
        return out
