"""Statement location, row extraction and narrative section detection.

PDF statements are located from title headers near the top of each page and
grouped with their continuation pages. Rows are reconstructed from extracted
text lines: trailing numeric columns are tied to the reporting periods detected
from the header, wrapped labels are re-joined, note references are stripped and
balance sheet sections (current vs non-current) are tracked as context.

Tabular inputs (Excel, CSV, JSON rows) use the same row-building rules with
explicit column indexes.
"""
from __future__ import annotations

import pathlib
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..models import (
    DocumentParseError,
    ParsedDocument,
    ParsedTable,
    RawRow,
    RawStatement,
    STATEMENT_TYPES,
)
from ..normalization import currency as currency_mod
from ..normalization import periods as periods_mod

# ---------------------------------------------------------------------------
# Title classification
# ---------------------------------------------------------------------------

_TITLE_REGEXES: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "other",
        (
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+comprehensive\s+(?:income|loss)(?:\s+and\s+other\s+comprehensive\s+income)?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+changes\s+in\s+(?:equity|shareholders'?\s+equity|stockholders'?\s+equity)$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+(?:stockholders'?|shareholders'?)\s+equity$"),
            re.compile(r"^notes\s+to\s+(?:the\s+)?consolidated\s+financial\s+statements$"),
            re.compile(r"^notes\s+to\s+(?:the\s+)?financial\s+statements$"),
            re.compile(r"^independent\s+auditor"),
            re.compile(r"^report\s+of\s+independent"),
            re.compile(r"^reports?\s+of\s+independent"),
        ),
    ),
    (
        "income_statement",
        (
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+operations(?:\s+and\s+comprehensive\s+(?:loss|income))?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+income(?:\s+and\s+comprehensive\s+(?:loss|income))?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+income\s+statements?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+profit\s+or\s+loss(?:\s+and\s+other\s+comprehensive\s+income)?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+earnings$"),
            re.compile(r"^statements?\s+of\s+operations$"),
            re.compile(r"^income\s+statements?$"),
            re.compile(r"^(?:合并|合併)?(?:利润表|利潤表|损益表|損益表)$"),
        ),
    ),
    (
        "balance_sheet",
        (
            re.compile(r"^(?:condensed\s+)?consolidated\s+balance\s+sheets?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+financial\s+(?:position|condition)$"),
            re.compile(r"^balance\s+sheets?$"),
            re.compile(r"^statements?\s+of\s+financial\s+position$"),
            re.compile(r"^(?:合并|合併)?(?:资产负债表|資產負債表)$"),
        ),
    ),
    (
        "cash_flow",
        (
            re.compile(r"^(?:condensed\s+)?consolidated\s+statements?\s+of\s+cash\s+flows?$"),
            re.compile(r"^(?:condensed\s+)?consolidated\s+cash\s+flows?\s+statements?$"),
            re.compile(r"^statements?\s+of\s+cash\s+flows?$"),
            re.compile(r"^cash\s+flows?\s+statements?$"),
            re.compile(r"^(?:合并|合併)?(?:现金流量表|現金流量表)$"),
        ),
    ),
)


def _normalize_title(text: str) -> str:
    value = str(text).lower().replace("\u2019", "'").replace("\u2018", "'")
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(r"\s*\((?:unaudited|audited|continued|cont\.?)\)\s*$", "", value)
    return value.strip(" :;")


def detect_statement_scope(text: str) -> str:
    """Classify a statement title or table label as consolidated, parent-company or unspecified."""
    normalized = str(text or "").lower().replace("\u2019", "'")
    if not normalized.strip():
        return "unspecified"
    if "consolidated" in normalized or "合并" in normalized or "合併" in normalized:
        return "consolidated"
    if "母公司" in normalized or "本公司" in normalized or re.search(r"\b(?:parent|company)\b", normalized):
        return "parent_company"
    return "unspecified"


def _page_scope(top_lines: list[str], title: str | None) -> str:
    texts = ([title] if title else []) + list(top_lines[:3])
    for text in texts:
        scope = detect_statement_scope(text or "")
        if scope != "unspecified":
            return scope
    return "unspecified"


def classify_statement_title(text: str) -> str | None:
    """Classify a title-like line as a target statement, another statement/notes, or None.

    Target statement titles are checked first; any remaining statement-like or
    notes/auditor heading is returned as ``"other"`` so it acts as a barrier
    that stops continuation-page grouping.
    """
    normalized = _normalize_title(text)
    if not normalized:
        return None
    for kind, patterns in _TITLE_REGEXES:
        if kind == "other":
            continue
        for pattern in patterns:
            if pattern.match(normalized):
                return kind
    for kind, patterns in _TITLE_REGEXES:
        if kind != "other":
            continue
        for pattern in patterns:
            if pattern.match(normalized):
                return "other"
    if re.match(r"^(?:condensed\s+)?(?:consolidated\s+)?statements?\s+of\s+", normalized):
        return "other"
    return None


def find_title_kind(lines_top: list[str]) -> tuple[str | None, str | None]:
    """Find a statement title among the top lines of a page (single or wrapped two lines)."""
    for index, line in enumerate(lines_top):
        kind = classify_statement_title(line)
        if kind:
            return kind, line.strip()
        if index + 1 < len(lines_top):
            joined = f"{line} {lines_top[index + 1]}"
            kind = classify_statement_title(joined)
            if kind:
                return kind, joined.strip()
    return None, None


# ---------------------------------------------------------------------------
# Numeric row parsing
# ---------------------------------------------------------------------------

_NUMBER_CORE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
VALUE_TOKEN_RE = re.compile(rf"^\(?(?:US\$|HK\$|\$)?[-+]?{_NUMBER_CORE}\)?$|^[—–-]$")
CURRENCY_TOKENS = {"$", "US$", "HK$", "¥", "RMB", "€", "£", "CNY", "USD", "HKD"}
_DASH_TOKENS = {"—", "–", "-"}

_NOTE_TOKEN_RE = re.compile(r"^(?:\d{1,3}(?:\([A-Za-z0-9ivx]+\))*|[A-Za-z]?\([ivx]+\)|\d{1,3}[a-z]?),?$")


def _is_value_token(token: str) -> bool:
    return bool(VALUE_TOKEN_RE.match(token))


def _parse_value_token(token: str) -> float:
    if token in _DASH_TOKENS:
        return 0.0
    negative = token.startswith("(") and token.endswith(")")
    cleaned = token
    if negative:
        cleaned = cleaned[1:-1]
    for symbol in ("US$", "HK$", "$", ",", "+"):
        cleaned = cleaned.replace(symbol, "")
    value = float(cleaned)
    return -value if negative else value


def _extract_trailing_values(tokens: list[str], n_columns: int) -> tuple[int, list[str]] | None:
    """Return (label_token_count, value_tokens) if the line ends with n_columns values."""
    if n_columns <= 0:
        return None
    values: list[str] = []
    index = len(tokens) - 1
    while index >= 0 and len(values) < n_columns:
        token = tokens[index]
        if token in CURRENCY_TOKENS and values:
            index -= 1
            continue
        if _is_value_token(token) and token not in CURRENCY_TOKENS:
            values.append(token)
            index -= 1
            continue
        break
    if len(values) < n_columns:
        return None
    values.reverse()
    if index >= 0 and tokens[index] in CURRENCY_TOKENS:
        index -= 1
    return index + 1, values


def _clean_display(text: str) -> str:
    value = re.sub(r"\s+", " ", text).strip()
    value = re.sub(r"^[\s\-–—•*·]+", "", value)
    value = value.strip(" :;")
    return value.strip()


def _strip_note_ref(text: str) -> tuple[str, str | None]:
    tokens = text.split()
    note_tokens: list[str] = []
    while tokens and _NOTE_TOKEN_RE.match(tokens[-1]):
        token = tokens.pop()
        note_tokens.insert(0, token)
        if not tokens or not tokens[-1].endswith(","):
            break
    if note_tokens:
        return " ".join(tokens), " ".join(note_tokens).strip(" ,")
    return text, None


def count_numeric_rows(lines: list[str], min_columns: int = 2) -> int:
    count = 0
    for line in lines:
        tokens = line.split()
        if len(tokens) < min_columns:
            continue
        if _extract_trailing_values(tokens, min_columns) is not None:
            count += 1
    return count


def _is_page_artifact(text: str) -> bool:
    if re.fullmatch(r"\d{1,4}", text):
        return True
    lowered = text.lower()
    if lowered in ("table of contents", "index"):
        return True
    return False


def classify_section(header_text: str) -> str | None:
    """Classify a balance sheet section header into a section context."""
    text = header_text.lower().replace("\u2019", "'").strip(" :")
    if not text or "total" in text:
        return None
    if any(token in text for token in ("非流动负债", "非流動負債")):
        return "noncurrent_liabilities"
    if any(token in text for token in ("非流动资产", "非流動資產")):
        return "noncurrent_assets"
    is_noncurrent = ("non-current" in text) or ("noncurrent" in text) or ("non current" in text)
    if "liabilities" in text:
        if is_noncurrent:
            return "noncurrent_liabilities"
        if "current liabilities" in text:
            return "current_liabilities"
        if "and" in text and any(token in text for token in ("stockholders", "shareholders", "equity", "owners")):
            return None  # composite "Liabilities and stockholders' equity" header
        return None
    if "流动负债" in text or "流動負債" in text:
        return "current_liabilities"
    if "current assets" in text or "流动资产" in text or "流動資產" in text:
        if is_noncurrent:
            return "noncurrent_assets"
        if "流动资产" in text or "流動資產" in text:
            return "noncurrent_assets" if ("非" in text) else "current_assets"
        return "current_assets"
    if "equity" in text or "deficit" in text or "权益" in text or "權益" in text or "股东" in text or "股東" in text:
        if "equity and liabilities" in text or "liabilities and equity" in text:
            return None
        return "equity"
    return None


_CONNECTORS = (
    ",", " of", " and", " to", " for", " in", " with", " at", " on", " by", " or", " the", " a", " an",
    " from", " as", " into", " upon", " through", " per", " under", "(", "/", "-",
)


def _should_merge(previous_line: str, label: str) -> bool:
    if not label:
        return True
    first_alpha = next((ch for ch in label if ch.isalpha()), "")
    if first_alpha and first_alpha.islower():
        return True
    previous = previous_line.strip().lower()
    if previous.endswith(_CONNECTORS):
        return True
    return False


def _looks_like_period_header(label: str, values: list[float | None], unlabeled: bool) -> bool:
    if not values or any(value is None for value in values):
        return False
    years = []
    for value in values:
        if isinstance(value, float) and value.is_integer() and 1990 <= value <= 2100:
            years.append(int(value))
    if len(years) != len(values) or len(set(years)) != len(years):
        return False
    normalized = re.sub(r"\s+", " ", label).strip().lower()
    return unlabeled or normalized in ("note", "notes", "note no.", "note ref")


def parse_pdf_rows(entries: list[tuple[int, str]], n_columns: int) -> list[RawRow]:
    """Parse PDF line entries into raw statement rows."""
    rows: list[RawRow] = []
    pending: list[str] = []
    current_header: str | None = None
    current_section: str | None = None

    def flush_header() -> None:
        nonlocal pending, current_header, current_section
        for pending_line in pending:
            cleaned_line = _clean_display(pending_line)
            if not cleaned_line:
                continue
            current_header = cleaned_line
            detected = classify_section(cleaned_line)
            if detected is not None:
                current_section = detected
        pending = []

    for page_no, raw_line in entries:
        line = raw_line.strip()
        if not line:
            continue
        tokens = line.split()
        split = _extract_trailing_values(tokens, n_columns)
        if split is not None:
            label_count, value_tokens = split
            label_text = " ".join(tokens[:label_count])
            label_text, note_ref = _strip_note_ref(label_text)
            label = _clean_display(label_text)
            unlabeled = not label
            if unlabeled:
                flush_header()
                header = current_header or "Unlabeled"
                label = f"{header} (subtotal)"
            elif pending and _should_merge(pending[-1], label):
                previous = _clean_display(pending[-1])
                if previous:
                    label = f"{previous} {label}".strip()
                pending = []
            else:
                flush_header()
            values = [_parse_value_token(token) for token in value_tokens]
            if _looks_like_period_header(label, values, unlabeled):
                continue
            rows.append(
                RawRow(
                    label=label,
                    values=values,
                    raw_values=list(value_tokens),
                    page=page_no,
                    sheet=None,
                    raw_line=line,
                    section=current_section,
                    unlabeled=unlabeled,
                    note_ref=note_ref,
                )
            )
            if current_section is not None:
                normalized_label = re.sub(r"\s+", " ", label).strip().lower()
                if normalized_label in ("total current liabilities", "total current assets"):
                    current_section = None
            continue

        cleaned = _clean_display(line)
        if not cleaned or _is_page_artifact(cleaned):
            continue
        pending.append(line)
        if len(pending) > 4:
            pending = pending[-4:]
    return rows


def parse_tabular_rows(
    rows: list[list[Any]],
    period_columns: list[tuple[int, int]],
    label_columns: list[int],
    statement_type: str,
) -> list[RawRow]:
    """Parse rectangular table rows using explicit period column indexes."""
    raw_rows: list[RawRow] = []
    pending: list[str] = []
    current_header: str | None = None
    current_section: str | None = None

    def flush_header() -> None:
        nonlocal pending, current_header, current_section
        for pending_line in pending:
            if not pending_line:
                continue
            current_header = pending_line
            detected = classify_section(pending_line)
            if detected is not None:
                current_section = detected
        pending = []

    max_column = max((col for col, _year in period_columns), default=-1)
    for row_index, row in enumerate(rows, start=1):
        cells = list(row) + [None] * max(0, max_column + 1 - len(row))
        label_parts = []
        for col in label_columns:
            if col < len(cells) and cells[col] is not None:
                text = str(cells[col]).strip()
                if text:
                    label_parts.append(text)
        label = _clean_display(" ".join(label_parts))
        values: list[float | None] = []
        raw_values: list[str] = []
        any_value = False
        for col, _year in period_columns:
            cell = cells[col] if col < len(cells) else None
            value = currency_mod.parse_numeric_cell(cell)
            if value is not None:
                any_value = True
            values.append(value)
            raw_values.append("" if cell is None else str(cell))

        if any_value:
            label, note_ref = _strip_note_ref(label)
            label = _clean_display(label)
            unlabeled = not label
            if unlabeled:
                flush_header()
                header = current_header or "Unlabeled"
                label = f"{header} (subtotal)"
            elif pending and _should_merge(pending[-1], label):
                previous = _clean_display(pending[-1])
                if previous:
                    label = f"{previous} {label}".strip()
                pending = []
            else:
                flush_header()
            if _looks_like_period_header(label, values, unlabeled):
                continue
            raw_rows.append(
                RawRow(
                    label=label,
                    values=values,
                    raw_values=raw_values,
                    page=None,
                    sheet=None,
                    raw_line=f"row {row_index}: {label}",
                    section=current_section,
                    unlabeled=unlabeled,
                    note_ref=note_ref,
                )
            )
            if current_section is not None and statement_type == "balance_sheet":
                if re.sub(r"\s+", " ", label).strip().lower() in ("total current liabilities", "total current assets"):
                    current_section = None
            continue

        if label:
            pending.append(label)
            if len(pending) > 4:
                pending = pending[-4:]
    return raw_rows


# ---------------------------------------------------------------------------
# Statement location
# ---------------------------------------------------------------------------

@dataclass
class StatementLocation:
    statement_type: str
    pages: list[int] = field(default_factory=list)
    title: str | None = None
    scope: str = "unspecified"
    ignored_pages: list[int] = field(default_factory=list)


def locate_pdf_statements(doc: ParsedDocument) -> tuple[dict[str, StatementLocation], list[str]]:
    """Locate the primary consolidated statements in a PDF document."""
    warnings: list[str] = []
    page_meta: list[dict[str, Any]] = []
    for page in doc.pages:
        top = page.lines[:14]
        kind, title = find_title_kind(top)
        page_meta.append(
            {
                "kind": kind,
                "title": title,
                "scope": _page_scope(top, title),
                "numeric": count_numeric_rows(page.lines, 2),
            }
        )

    candidates: dict[str, list[StatementLocation]] = {kind: [] for kind in STATEMENT_TYPES}
    index = 0
    total = len(page_meta)
    while index < total:
        kind = page_meta[index]["kind"]
        if kind not in STATEMENT_TYPES:
            index += 1
            continue

        confirmed = None
        for lookahead in range(index, min(index + 3, total)):
            if lookahead > index and page_meta[lookahead]["kind"] is not None:
                break
            if page_meta[lookahead]["numeric"] >= 4:
                confirmed = lookahead
                break
        if confirmed is None:
            index += 1
            continue

        pages = list(range(index, confirmed + 1))
        next_index = confirmed + 1
        max_continuation_pages = 12
        truncated = False
        while next_index < total:
            next_kind = page_meta[next_index]["kind"]
            if next_kind is not None and next_kind != kind:
                break
            if next_kind is None and page_meta[next_index]["numeric"] < 3:
                break
            if next_index - confirmed > max_continuation_pages:
                truncated = True
                break
            pages.append(next_index)
            next_index += 1
        if truncated:
            warnings.append(
                f"Statement '{kind}' starting on page {index + 1} may continue beyond page {pages[-1] + 1}; "
                f"continuation grouping stopped after {max_continuation_pages} following pages. "
                "Review the statement manually for additional pages."
            )

        candidates[kind].append(
            StatementLocation(
                statement_type=kind,
                pages=[p + 1 for p in pages],
                title=page_meta[index]["title"],
                scope=page_meta[index]["scope"],
            )
        )
        index = next_index

    # Some reports repeat abbreviated statements inside MD&A. The primary
    # consolidated statements sit next to the other two primary statements, so
    # pick the candidate closest to the other statement types' candidates.
    locations: dict[str, StatementLocation] = {}
    for kind in STATEMENT_TYPES:
        group = candidates[kind]
        if not group:
            continue
        if len(group) == 1:
            locations[kind] = group[0]
            continue
        # Prefer statements explicitly titled consolidated; fall back to the
        # proximity heuristic only when no consolidated candidate exists.
        consolidated = [item for item in group if item.scope == "consolidated"]
        pool = consolidated or group
        reference_points = [
            other.pages[0]
            for other_kind in STATEMENT_TYPES
            if other_kind != kind
            for other in candidates[other_kind]
        ]
        if reference_points:
            chosen = min(pool, key=lambda item: (min(abs(item.pages[0] - ref) for ref in reference_points), item.pages[0]))
        else:
            chosen = max(pool, key=lambda item: len(item.pages))
        chosen.ignored_pages = [page for item in group if item is not chosen for page in item.pages]
        locations[kind] = chosen

    for kind, location in locations.items():
        if location.ignored_pages:
            warnings.append(
                f"Additional '{kind}' statement pages {location.ignored_pages} were found and ignored; "
                f"pages {location.pages} were used as the primary consolidated statements."
            )
        if location.scope == "parent_company":
            warnings.append(
                f"Selected '{kind}' statement on pages {location.pages} appears to be parent-company-only "
                f"(title: '{location.title}'); consolidated statements were not found."
            )
        elif location.scope != "consolidated":
            warnings.append(
                f"Selected '{kind}' statement on pages {location.pages} is not explicitly marked as consolidated "
                f"(title: '{location.title}'); verify the statement scope."
            )
    return locations, warnings


# ---------------------------------------------------------------------------
# Statement extraction
# ---------------------------------------------------------------------------

def _pick_header_text(header_lines: list[str]) -> str:
    return "\n".join(header_lines)


def _extract_pdf_statement(doc: ParsedDocument, location: StatementLocation, market: str | None) -> RawStatement:
    entries: list[tuple[int, str]] = []
    header_region: list[str] = []
    for page_no in location.pages:
        page = doc.pages[page_no - 1]
        entries.extend((page_no, line) for line in page.lines)
        header_region.extend(page.lines[:16])

    years = periods_mod.detect_years_from_lines(header_region)
    period_type = periods_mod.detect_period_type(" ".join(header_region))
    month_day = periods_mod.detect_month_day(header_region)
    period_list = periods_mod.build_periods(years, period_type, month_day)
    if not period_list:
        raise DocumentParseError(
            f"Could not identify reporting period columns for the {location.statement_type} on pages {location.pages}.",
            code="period_detection_failed",
            hint="The statement header must show at least one reporting year column.",
        )

    header_text = _pick_header_text(header_region)
    statement_text = "\n".join(line for _, line in entries)
    currency = currency_mod.detect_currency(header_text, statement_text, market=market)
    unit = currency_mod.detect_unit(header_text)
    warnings: list[str] = []
    if not unit["detected"]:
        warnings.append(
            f"Reporting unit was not explicitly detected for {location.statement_type} on pages {location.pages}; values were kept in 'units'."
        )
    if currency["code"] is None:
        warnings.append(
            f"Reporting currency was not detected for {location.statement_type} on pages {location.pages}."
        )
    rows = parse_pdf_rows(entries, len(period_list))
    return RawStatement(
        statement_type=location.statement_type,
        pages=list(location.pages),
        sheet_names=[],
        periods=period_list,
        currency_code=currency["code"],
        currency_symbol=currency["symbol"],
        currency_evidence=currency["evidence"],
        unit_label=unit["label"],
        unit_scale=float(unit["scale"]),
        unit_evidence=unit["evidence"],
        rows=rows,
        header_lines=header_region,
        title=location.title,
        scope=location.scope,
        warnings=warnings,
    )


_NOTE_COLUMN_NAMES = {"note", "notes", "note no", "note no.", "note ref", "note reference", "ref", "reference", "附註", "附注"}


def _table_scope(table: ParsedTable, rows: list[list[Any]]) -> str:
    texts = [table.name or ""]
    texts.extend(" ".join(str(cell) for cell in row if cell is not None) for row in rows[:6])
    scopes = {detect_statement_scope(text) for text in texts if text}
    if "consolidated" in scopes:
        return "consolidated"
    if "parent_company" in scopes:
        return "parent_company"
    return "unspecified"


def _table_statement_type(table: ParsedTable, rows: list[list[Any]]) -> tuple[str | None, str | None]:
    if table.statement_hint:
        return table.statement_hint, table.name
    kind = classify_statement_title(table.name.replace("_", " "))
    if kind in STATEMENT_TYPES:
        return kind, table.name
    for row in rows[:4]:
        texts = [str(cell).strip() for cell in row if isinstance(cell, str) and cell.strip()]
        for text in texts:
            kind = classify_statement_title(text)
            if kind in STATEMENT_TYPES:
                return kind, text
        joined = " ".join(texts)
        if joined:
            kind = classify_statement_title(joined)
            if kind in STATEMENT_TYPES:
                return kind, joined
    return None, None


def _rows_to_text(rows: list[list[Any]], limit: int = 8) -> str:
    lines = []
    for row in rows[:limit]:
        parts = [str(cell) for cell in row if cell is not None and str(cell).strip()]
        if parts:
            lines.append(" ".join(parts))
    return "\n".join(lines)


def _extract_tabular_statement(table: ParsedTable, rows: list[list[Any]], statement_type: str, title: str | None, market: str | None) -> RawStatement | None:
    # Locate header row and period columns.
    period_columns: list[tuple[int, int]] = []
    header_index = -1
    if table.periods_hint:
        years = [int(year) for year in table.periods_hint]
        for row_index, row in enumerate(rows[:12]):
            found = []
            for col, cell in enumerate(row):
                year = periods_mod.is_year_token(cell)
                if year is not None and year in years:
                    found.append((col, year))
            if len(found) == len(years):
                period_columns = found
                header_index = row_index
                break
        if header_index < 0:
            # Header row absent: values start in column 1 in period order.
            period_columns = [(index + 1, year) for index, year in enumerate(years)]
            header_index = -1
            # Remove any title rows that carry no values so row parsing starts after them.
    else:
        for row_index, row in enumerate(rows[:12]):
            found = []
            for col, cell in enumerate(row):
                year = periods_mod.is_year_token(cell)
                if year is not None and (not found or year != found[-1][1]):
                    found.append((col, year))
            if len(found) >= 2:
                period_columns = found
                header_index = row_index
                break

    if not period_columns:
        return None

    if header_index >= 0:
        header_row = rows[header_index]
        first_period_col = period_columns[0][0]
        note_columns = set()
        for col in range(0, first_period_col):
            cell = header_row[col] if col < len(header_row) else None
            if isinstance(cell, str) and cell.strip().lower() in _NOTE_COLUMN_NAMES:
                note_columns.add(col)
        label_columns = [col for col in range(0, first_period_col) if col not in note_columns]
        data_rows = rows[header_index + 1:]
        title_rows = rows[:header_index]
    else:
        label_columns = [0]
        data_rows = rows
        title_rows = []

    if not label_columns:
        label_columns = [0]

    period_list = periods_mod.build_periods(
        [year for _, year in period_columns],
        periods_mod.detect_period_type(_rows_to_text(title_rows, 4)),
        periods_mod.detect_month_day(_rows_to_text(title_rows, 4).splitlines()),
    )

    header_text_parts = []
    if table.unit_hint:
        header_text_parts.append(str(table.unit_hint))
    if table.currency_hint:
        header_text_parts.append(str(table.currency_hint))
    header_text_parts.append(_rows_to_text(title_rows, 6))
    header_text = "\n".join(part for part in header_text_parts if part)

    if table.currency_hint:
        hint = str(table.currency_hint).strip()
        currency = currency_mod.detect_currency(hint, "", market=market)
        if currency["code"] is None:
            upper = hint.upper()
            if upper in currency_mod.CURRENCY_CODES:
                currency = {"code": upper, "symbol": hint, "evidence": f"explicit currency hint '{hint}'"}
    else:
        currency = currency_mod.detect_currency(header_text, _rows_to_text(data_rows, 40), market=market)

    unit = currency_mod.parse_unit_hint(table.unit_hint) if table.unit_hint else None
    if unit is None:
        unit = currency_mod.detect_unit(header_text)

    parsed_rows = parse_tabular_rows(data_rows, period_columns, label_columns, statement_type)
    for raw_row in parsed_rows:
        raw_row.sheet = table.name

    warnings: list[str] = []
    if not unit["detected"]:
        warnings.append(f"Reporting unit was not detected for sheet '{table.name}'; values were kept in 'units'.")
    if currency["code"] is None:
        warnings.append(f"Reporting currency was not detected for sheet '{table.name}'.")

    return RawStatement(
        statement_type=statement_type,
        pages=[],
        sheet_names=[table.name],
        periods=period_list,
        currency_code=currency["code"],
        currency_symbol=currency["symbol"],
        currency_evidence=currency["evidence"],
        unit_label=unit["label"],
        unit_scale=float(unit["scale"]),
        unit_evidence=unit["evidence"],
        rows=parsed_rows,
        header_lines=header_text.splitlines(),
        title=title,
        scope=_table_scope(table, rows),
        warnings=warnings,
    )


def detect_market(doc: ParsedDocument) -> tuple[str | None, str | None]:
    text = doc.full_text()
    if re.search(r"\bform\s+10-k\b", text, re.IGNORECASE) or re.search(
        r"securities and exchange commission", text, re.IGNORECASE
    ) and re.search(r"annual report pursuant to section 13", text, re.IGNORECASE):
        return "US", "Form 10-K / SEC filing reference"
    if re.search(r"Hong Kong Companies Ordinance|The Stock Exchange of Hong Kong|HKEX|Hong Kong Exchanges and Clearing", text):
        return "HK", "Hong Kong listing / Companies Ordinance reference"
    return None, None


def extract_statements(doc: ParsedDocument) -> tuple[dict[str, RawStatement], list[str]]:
    """Extract raw statements (rows + header context) from a parsed document."""
    warnings: list[str] = []
    statements: dict[str, RawStatement] = {}
    market, _ = detect_market(doc)

    if doc.file_format == "pdf":
        locations, locate_warnings = locate_pdf_statements(doc)
        warnings.extend(locate_warnings)
        for statement_type in STATEMENT_TYPES:
            location = locations.get(statement_type)
            if location is None:
                continue
            raw = _extract_pdf_statement(doc, location, market)
            statements[statement_type] = raw
            warnings.extend(raw.warnings)
        return statements, warnings

    seen_types: set[str] = set()
    for table in doc.tables:
        rows = table.rows
        statement_type, title = _table_statement_type(table, rows)
        if statement_type not in STATEMENT_TYPES:
            warnings.append(f"Table '{table.name}' was not recognized as a primary financial statement and was skipped.")
            continue
        duplicate = statement_type in seen_types
        raw = None
        if duplicate:
            candidate_scope = _table_scope(table, rows)
            existing_scope = statements[statement_type].scope
            if existing_scope != "consolidated" and candidate_scope == "consolidated":
                parsed = _extract_tabular_statement(table, rows, statement_type, title, market)
                if parsed is not None:
                    raw = parsed
                    warnings.append(
                        f"Table '{table.name}' (consolidated) replaces earlier unqualified table "
                        f"'{statements[statement_type].sheet_names[0] if statements[statement_type].sheet_names else 'unknown'}' "
                        f"for statement type '{statement_type}'."
                    )
                    statements[statement_type] = raw
                    warnings.extend(f"[{table.name}] {item}" for item in raw.warnings)
                    continue
            warnings.append(
                f"Table '{table.name}' repeats statement type '{statement_type}'; the first table was kept and this one was ignored."
            )
            continue
        raw = _extract_tabular_statement(table, rows, statement_type, title, market)
        if raw is None:
            warnings.append(
                f"Table '{table.name}' ({statement_type}) has no recognizable reporting-period columns and was skipped."
            )
            continue
        seen_types.add(statement_type)
        statements[statement_type] = raw
        warnings.extend(f"[{table.name}] {item}" for item in raw.warnings)

    for statement_type, raw in statements.items():
        if raw.scope == "parent_company":
            warnings.append(
                f"Selected '{statement_type}' table '{raw.sheet_names[0] if raw.sheet_names else raw.title}' appears to be "
                "parent-company-only; consolidated statements were not found."
            )
        elif raw.scope != "consolidated":
            warnings.append(
                f"Selected '{statement_type}' table '{raw.sheet_names[0] if raw.sheet_names else raw.title}' is not explicitly "
                "marked as consolidated; verify the statement scope."
            )
    return statements, warnings


# ---------------------------------------------------------------------------
# Narrative sections (for LLM context only; never used to adjust values)
# ---------------------------------------------------------------------------

_NARRATIVE_SPECS: tuple[tuple[str, str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "management_discussion",
        "Management Discussion and Analysis",
        (
            re.compile(r"management'?s\s+discussion\s+and\s+analysis", re.IGNORECASE),
            re.compile(r"management\s+discussion\s+and\s+analysis", re.IGNORECASE),
            re.compile(r"管理層討論與分析|管理層討論及分析|管理层讨论与分析"),
        ),
    ),
    (
        "notes_to_financial_statements",
        "Notes to Financial Statements",
        (
            re.compile(r"notes\s+to\s+(?:the\s+)?(?:consolidated\s+)?financial\s+statements", re.IGNORECASE),
            re.compile(r"財務報表附註|财务报表附注"),
        ),
    ),
    (
        "accounting_policies",
        "Accounting Policies",
        (
            re.compile(r"summary\s+of\s+(?:significant|material)\s+accounting\s+policies", re.IGNORECASE),
            re.compile(r"significant\s+accounting\s+policies|material\s+accounting\s+policies", re.IGNORECASE),
            re.compile(r"主要會計政策|主要会计政策"),
        ),
    ),
    (
        "segment_information",
        "Segment Information",
        (
            re.compile(r"segment\s+information|reportable\s+segments", re.IGNORECASE),
            re.compile(r"分部資料|分部信息"),
        ),
    ),
    (
        "significant_accounting_estimates",
        "Significant Accounting Estimates",
        (
            re.compile(r"critical\s+accounting\s+(?:estimates|policies)", re.IGNORECASE),
            re.compile(r"significant\s+accounting\s+(?:estimates|judgements|judgments)", re.IGNORECASE),
            re.compile(r"重要會計估計|重要会计估计|關鍵審計事項|关键审计事项"),
        ),
    ),
)


def _compress_page_ranges(pages: list[int]) -> list[str]:
    """Compress sorted page numbers into printable ranges such as '141-273'."""
    if not pages:
        return []
    ordered = sorted(set(pages))
    ranges: list[str] = []
    start = previous = ordered[0]
    for page in ordered[1:]:
        if page == previous + 1:
            previous = page
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = page
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return ranges


def _heading_like(line: str) -> bool:
    """Reject lines that are clearly body text rather than headings."""
    text = line.strip()
    if not text or len(text) > 110:
        return False
    if re.search(r"[a-z]\.\s+[A-Za-z]", text):
        return False
    if text.endswith((".", ",", ";")):
        return False
    return True


def locate_narrative_sections(doc: ParsedDocument) -> list[dict[str, Any]]:
    """Locate narrative sections (headings and pages/sheets) for context."""
    results: list[dict[str, Any]] = []
    if doc.pages:
        for key, title, patterns in _NARRATIVE_SPECS:
            pages: list[int] = []
            first_heading: str | None = None
            first_excerpt: str | None = None
            for page in doc.pages:
                matched_heading = None
                matched_index = -1
                for index, line in enumerate(page.lines[:30]):
                    if not _heading_like(line):
                        continue
                    normalized = line.replace("\u2019", "'")
                    if any(pattern.search(normalized) for pattern in patterns):
                        matched_heading = line.strip()
                        matched_index = index
                        break
                if matched_heading:
                    pages.append(page.number)
                    if first_heading is None:
                        first_heading = matched_heading[:160]
                        following = " ".join(page.lines[matched_index + 1: matched_index + 5]).strip()
                        first_excerpt = following[:400] if following else None
            if pages:
                results.append(
                    {
                        "section": key,
                        "title": title,
                        "page_ranges": _compress_page_ranges(pages),
                        "first_heading": first_heading,
                        "excerpt": first_excerpt,
                        "source": "pdf_pages",
                    }
                )
        return results

    for table in doc.tables:
        text_lines: list[tuple[int, str]] = []
        for row_index, row in enumerate(table.rows, start=1):
            joined = " ".join(str(cell).strip() for cell in row if cell is not None and str(cell).strip())
            if joined:
                text_lines.append((row_index, joined))
        for key, title, patterns in _NARRATIVE_SPECS:
            heading = None
            excerpt = None
            row_numbers: list[int] = []
            for position, (row_index, line) in enumerate(text_lines):
                normalized = line.replace("\u2019", "'")
                if any(pattern.search(normalized) for pattern in patterns):
                    row_numbers.append(row_index)
                    if heading is None:
                        heading = line[:160]
                        following = " ".join(text for _, text in text_lines[position + 1: position + 3]).strip()
                        excerpt = following[:400] if following else None
            if heading:
                results.append(
                    {
                        "section": key,
                        "title": title,
                        "pages": [],
                        "sheets": [table.name],
                        "rows": row_numbers[:20],
                        "first_heading": heading,
                        "excerpt": excerpt,
                        "source": "table_rows",
                    }
                )
    return results


# ---------------------------------------------------------------------------
# Company name heuristic
# ---------------------------------------------------------------------------

_CORP_SUFFIX_RE = re.compile(
    r"^(?:[A-Z][A-Za-z0-9&.,'()\- ]{1,70}?)\s+(?i:Incorporated|Inc\.?|Corporation|Corp\.?|Company|Limited|Ltd\.?|PLC|N\.V\.|SE|Holdings Limited|Group Limited|Group)$"
)
_CHINESE_CORP_RE = re.compile(
    r"^[\u4e00-\u9fffA-Za-z0-9（）()·\s]{2,40}?"
    r"(?:股份有限公司|集團有限公司|集团有限公司|控股有限公司|有限责任公司|有限公司|集團公司|集团公司|公司)$"
)
_CORP_EXCLUDE = (
    "stock exchange", "annual report", "consolidated", "statement", "notes", "auditor", "accounting",
    "pricewaterhouse", "deloitte", "kpmg", "ernst", "report", "securities", "commission", "attributable",
    "equity", "owners", "shareholders", "stockholders", "non-controlling", "noncontrolling", "liabilities",
    "assets", "profit", "loss", "interests", "payable", "receivable", "deferred", "amounts due", "balance",
    "cash flow", "fair value", "financial", "shares", "capital", "reserve", "reserves", "dividend",
    "資產負債表", "资产负债表", "利潤表", "利润表", "現金流量表", "现金流量表", "財務報表", "财务报表",
    "附註", "附注", "年度報告", "年度报告", "核數師", "核数师", "會計師", "会计师",
)


def detect_company_name(doc: ParsedDocument, raw_statements: dict[str, RawStatement] | None = None) -> str | None:
    counter: Counter[str] = Counter()
    if doc.pages:
        for page in doc.pages:
            for line in page.lines[:8]:
                candidate = re.sub(r"^\d+\s+", "", line.strip())
                lowered = candidate.lower()
                if any(token in lowered for token in _CORP_EXCLUDE):
                    continue
                if _CORP_SUFFIX_RE.match(candidate) or _CHINESE_CORP_RE.match(candidate):
                    counter[candidate] += 1
    elif raw_statements:
        for raw in raw_statements.values():
            for line in raw.header_lines:
                candidate = line.strip()
                lowered = candidate.lower()
                if any(token in lowered for token in _CORP_EXCLUDE):
                    continue
                if _CORP_SUFFIX_RE.match(candidate) or _CHINESE_CORP_RE.match(candidate):
                    counter[candidate] += 1
    if not counter:
        return None
    best_count = max(counter.values())
    for page in doc.pages[:5] if doc.pages else []:
        for line in page.lines[:12]:
            candidate = re.sub(r"^\d+\s+", "", line.strip())
            if counter.get(candidate) == best_count:
                return candidate
    for candidate, count in counter.items():
        if count == best_count:
            return candidate
    return None
