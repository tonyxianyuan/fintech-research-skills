"""Accounting-standard adapter base class.

Adapters supply standard-specific terminology and document presentation
differences. They never convert amounts between standards and never adjust
reported values; field mapping is not a claim of measurement equivalence.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class StandardAdapter:
    key: str
    standard: str
    extra_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    extra_prefix_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    presentation_notes: tuple[str, ...] = ()
    non_comparable_metrics: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def describe(self) -> dict:
        return {
            "key": self.key,
            "standard": self.standard,
            "presentation_notes": list(self.presentation_notes),
            "non_comparable_metrics": list(self.non_comparable_metrics),
            "limitations": list(self.limitations),
        }
