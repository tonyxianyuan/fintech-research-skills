"""Accounting-standard detection and adapter selection."""
from __future__ import annotations

import re
from typing import Any, Iterable

from .base import StandardAdapter
from . import cas, hkfrs_ifrs, us_gaap
from ..models import ParsedPage

GENERIC = StandardAdapter(
    key="generic",
    standard="unknown",
    presentation_notes=("No accounting standard disclosure was identified; universal terminology aliases are used.",),
    limitations=("Accounting standard was not identified from the document disclosures; interpretation of standard-specific presentation differences is unavailable.",),
)

_ADAPTERS: dict[str, StandardAdapter] = {
    "us_gaap": us_gaap.ADAPTER,
    "hkfrs_ifrs": hkfrs_ifrs.ADAPTER,
    "cas": cas.ADAPTER,
    "generic": GENERIC,
}

# (standard label, adapter key, compiled regexes), in priority order for ties.
_DETECTION_RULES: tuple[tuple[str, str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "US GAAP",
        "us_gaap",
        (
            re.compile(r"accounting principles generally accepted in the United States", re.IGNORECASE),
            re.compile(r"generally accepted accounting principles in the United States", re.IGNORECASE),
            re.compile(r"\bU\.?\s?S\.?\s+GAAP\b"),
            re.compile(r"\bUnited States GAAP\b"),
        ),
    ),
    (
        "HKFRS",
        "hkfrs_ifrs",
        (
            re.compile(r"\bHKFRSs?\b"),
            re.compile(r"Hong Kong Financial Reporting Standards", re.IGNORECASE),
        ),
    ),
    (
        "IFRS",
        "hkfrs_ifrs",
        (
            re.compile(r"IFRS Accounting Standards", re.IGNORECASE),
            re.compile(r"International Financial Reporting Standards", re.IGNORECASE),
        ),
    ),
    (
        "CAS",
        "cas",
        (
            re.compile(r"China Accounting Standards", re.IGNORECASE),
            re.compile(r"Chinese Accounting Standards", re.IGNORECASE),
            re.compile(r"Accounting Standards for Business Enterprises", re.IGNORECASE),
            re.compile(r"\bASBE\b"),
            re.compile(r"企业会计准则|企業會計準則"),
        ),
    ),
)


def get_adapter(key: str) -> StandardAdapter:
    return _ADAPTERS.get(key, GENERIC)


def detect_accounting_standard(pages: Iterable[ParsedPage] | str) -> dict[str, Any]:
    """Identify the accounting standard from disclosures in the document text.

    Scans every page for explicit standard references and returns the standard
    whose first disclosure appears earliest (priority order breaks ties). Only
    disclosed evidence is used; the listing market or ticker is never consulted.
    """
    if isinstance(pages, str):
        page_texts = [(1, pages)]
    else:
        page_texts = [(page.number, page.text) for page in pages]

    candidates: list[tuple[int, int, str, str, str]] = []
    for priority, (label, adapter_key, patterns) in enumerate(_DETECTION_RULES):
        for page_number, text in page_texts:
            found = None
            for pattern in patterns:
                match = pattern.search(text)
                if match:
                    found = match.group(0)
                    break
            if found:
                candidates.append((page_number, priority, label, adapter_key, found))
                break

    if not candidates:
        return {
            "accounting_standard": "unknown",
            "adapter_key": "generic",
            "evidence": [],
            "warnings": [
                "Accounting standard could not be identified from document disclosures; universal aliases were used."
            ],
        }

    candidates.sort(key=lambda item: (item[0], item[1]))
    page_number, _priority, accounting_standard, adapter_key, evidence = candidates[0]
    result = {
        "accounting_standard": accounting_standard,
        "adapter_key": adapter_key,
        "evidence": [{"page": page_number, "phrase": evidence}],
        "warnings": [],
    }
    others = sorted({item[2] for item in candidates if item[2] != accounting_standard})
    if others:
        result["warnings"].append(
            "Additional accounting standard references were found (%s); '%s' was selected from the earliest disclosure."
            % (", ".join(others), accounting_standard)
        )
    return result
