"""Shared data types, constants and exceptions for the Financial Statement Analyzer.

This module contains no numerical or LLM logic. It defines the neutral
vocabulary used by parsers, adapters, normalization, validation and analysis.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"

STATEMENT_TYPES = ("income_statement", "balance_sheet", "cash_flow")
STATEMENT_TITLES = {
    "income_statement": "Income Statement",
    "balance_sheet": "Balance Sheet",
    "cash_flow": "Cash Flow Statement",
}

SUPPORTED_FORMATS = ("pdf", "xlsx", "csv", "json")
SUPPORTED_ACCOUNTING_STANDARDS = ("US GAAP", "HKFRS", "IFRS", "CAS")


class FinancialStatementAnalyzerError(Exception):
    """Base error with a structured, JSON-serializable representation."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "analysis_error",
        hint: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": type(self).__name__,
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "details": self.details,
        }


class UnsupportedDocumentError(FinancialStatementAnalyzerError):
    """The document cannot be analysed with the available text extraction."""


class DocumentParseError(FinancialStatementAnalyzerError):
    """The input file is malformed, unreadable or in an unsupported layout."""


class InputValidationError(FinancialStatementAnalyzerError):
    """Caller-supplied arguments or structured input are invalid."""


@dataclass
class ParsedPage:
    """One PDF page with extracted text and non-empty stripped lines."""

    number: int
    text: str
    lines: list[str]


@dataclass
class ParsedTable:
    """A rectangular table from Excel, CSV or JSON input."""

    name: str
    rows: list[list[Any]]
    statement_hint: str | None = None
    periods_hint: list[int] | None = None
    currency_hint: str | None = None
    unit_hint: str | None = None
    company_hint: str | None = None


@dataclass
class ParsedDocument:
    """Format-neutral representation of an input document."""

    source_path: str | None
    file_name: str
    file_format: str
    pages: list[ParsedPage] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)
    normalized_payload: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    text_available: bool = True

    def full_text(self) -> str:
        if self.pages:
            return "\n".join(page.text for page in self.pages)
        parts = []
        for table in self.tables:
            for row in table.rows:
                parts.append(" ".join("" if cell is None else str(cell) for cell in row))
        return "\n".join(parts)


@dataclass
class RawRow:
    """One extracted statement row before canonical field mapping."""

    label: str
    values: list[float | None]
    raw_values: list[str]
    page: int | None
    sheet: str | None
    raw_line: str
    section: str | None = None
    unlabeled: bool = False
    note_ref: str | None = None


@dataclass
class RawStatement:
    """Rows and header context extracted from one primary statement."""

    statement_type: str
    pages: list[int]
    sheet_names: list[str]
    periods: list[dict[str, Any]]
    currency_code: str | None
    currency_symbol: str | None
    currency_evidence: str | None
    unit_label: str
    unit_scale: float
    unit_evidence: str | None
    rows: list[RawRow]
    header_lines: list[str]
    title: str | None
    scope: str = "unspecified"
    warnings: list[str] = field(default_factory=list)
