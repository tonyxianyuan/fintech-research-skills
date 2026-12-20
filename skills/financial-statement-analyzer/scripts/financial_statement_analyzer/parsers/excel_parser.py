"""Excel (.xlsx) parser using only the standard library (zipfile + XML).

The workbook is read into rectangular tables (one per worksheet) with cell
values as strings or floats. Legacy binary .xls files are unsupported.
"""
from __future__ import annotations

import pathlib
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Any

from ..models import DocumentParseError, ParsedDocument, ParsedTable
from ..normalization.currency import parse_numeric_cell

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CELL_REF_RE = re.compile(r"([A-Za-z]+)(\d+)")


def _column_index(ref: str) -> int:
    match = _CELL_REF_RE.match(ref or "")
    if not match:
        return 0
    letters = match.group(1).upper()
    index = 0
    for char in letters:
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def _read_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    strings: list[str] = []
    for si in root.findall(f"{{{_MAIN_NS}}}si"):
        parts = [node.text or "" for node in si.iter(f"{{{_MAIN_NS}}}t")]
        strings.append("".join(parts))
    return strings


def _read_sheet(xml_bytes: bytes, shared: list[str]) -> list[list[Any]]:
    root = ET.fromstring(xml_bytes)
    rows: list[list[Any]] = []
    for row_el in root.iter(f"{{{_MAIN_NS}}}row"):
        cells: dict[int, Any] = {}
        for cell in row_el.findall(f"{{{_MAIN_NS}}}c"):
            ref = cell.get("r", "")
            col = _column_index(ref)
            cell_type = cell.get("t", "n")
            value_el = cell.find(f"{{{_MAIN_NS}}}v")
            if cell_type == "inlineStr":
                text_parts = [node.text or "" for node in cell.iter(f"{{{_MAIN_NS}}}t")]
                value: Any = "".join(text_parts)
            elif value_el is None or value_el.text is None:
                value = None
            elif cell_type == "s":
                try:
                    value = shared[int(value_el.text)]
                except (ValueError, IndexError):
                    value = value_el.text
            elif cell_type == "b":
                value = value_el.text == "1"
            elif cell_type == "str":
                value = value_el.text
            else:
                value = parse_numeric_cell(value_el.text)
            cells[col] = value
        if not cells:
            rows.append([])
            continue
        width = max(cells) + 1
        rows.append([cells.get(i) for i in range(width)])
    return rows


def parse_xlsx(file_path: str | pathlib.Path) -> ParsedDocument:
    path = pathlib.Path(file_path)
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DocumentParseError(
            f"Could not open Excel workbook '{path.name}': {exc}",
            code="xlsx_read_error",
            hint="Ensure the file is a valid .xlsx (Office Open XML) workbook.",
        ) from exc

    with archive:
        names = set(archive.namelist())
        if "xl/workbook.xml" not in names:
            raise DocumentParseError(
                f"'{path.name}' is not a valid .xlsx workbook (missing xl/workbook.xml).",
                code="xlsx_read_error",
            )
        shared = _read_shared_strings(archive)

        rels: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rel_root = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            for rel in rel_root.findall(f"{{{_PKG_REL_NS}}}Relationship"):
                rels[rel.get("Id", "")] = rel.get("Target", "")

        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        tables: list[ParsedTable] = []
        for sheet in workbook.iter(f"{{{_MAIN_NS}}}sheet"):
            name = sheet.get("name", "Sheet")
            rel_id = sheet.get(f"{{{_REL_NS}}}id", "")
            target = rels.get(rel_id, "")
            if target.startswith("/"):
                target = target.lstrip("/")
            elif not target.startswith("xl/"):
                target = f"xl/{target}"
            if target not in names:
                continue
            rows = _read_sheet(archive.read(target), shared)
            tables.append(ParsedTable(name=name, rows=rows))

    if not tables:
        raise DocumentParseError(
            f"Excel workbook '{path.name}' contains no readable worksheets.",
            code="xlsx_read_error",
        )

    metadata = {
        "file_format": "xlsx",
        "sheet_names": [table.name for table in tables],
    }
    return ParsedDocument(
        source_path=str(path),
        file_name=path.name,
        file_format="xlsx",
        tables=tables,
        metadata=metadata,
        text_available=True,
    )
