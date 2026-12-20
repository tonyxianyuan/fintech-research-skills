"""Local loaders for user-supplied market snapshots and historical prices.

Supported inputs are in-memory Python records, JSON text, local CSV, local
Excel (``.xlsx`` / ``.xlsm`` via the Financial Statement Analyzer's standard-
library OOXML reader) and JSON files. No network access, scraping or automatic
data retrieval is performed. Header matching is case-insensitive and supports
common English and Chinese column names.

All prices and snapshots are returned as plain dictionaries with explicit
data-quality issues; missing values are kept as ``None`` and never replaced by
zero or interpolated.
"""
from __future__ import annotations

import csv
import io
import json
import math
import pathlib
import sys
from typing import Any

from .models import LICENSING_FIELDS, DataLoadError, InputValidationError, issue
from .normalization.currency import normalize_currency
from .normalization.periods import parse_date
from .normalization.ticker import normalize_ticker

SNAPSHOT_ALIASES: dict[str, tuple[str, ...]] = {
    "ticker": ("ticker", "symbol", "code", "stock_code", "ticker_symbol", "股票代码", "证券代码"),
    "company_name": ("company_name", "company", "name", "issuer", "公司名称", "公司"),
    "market": ("market", "exchange", "listing_market", "市场"),
    "observation_date": ("observation_date", "as_of_date", "as_of", "as of date", "date", "观察日期", "日期"),
    "price": ("price", "stock_price", "last_price", "close", "close_price", "closing_price", "价格", "收盘价"),
    "currency": ("currency", "trading_currency", "price_currency", "货币", "币种", "交易货币"),
    "shares_outstanding": ("shares_outstanding", "shares", "shares_issued", "总股本", "已发行股份", "流通股数"),
    "share_class": ("share_class", "share_type", "class", "股份类别", "股票类别"),
    "market_cap": ("market_cap", "market_capitalization", "市值"),
    "source": ("source", "data_source", "来源", "数据来源"),
    "data_timestamp": ("data_timestamp", "timestamp", "retrieved_at", "数据时间戳"),
    "forward_eps": ("forward_eps", "forecast_eps", "forward earnings per share", "预期每股收益"),
    "forward_eps_period": ("forward_eps_period", "forecast_period", "预期期间"),
    "forward_eps_source": ("forward_eps_source", "forecast_source", "预期数据来源"),
    "exchange_rate": ("exchange_rate", "fx_rate", "汇率"),
    "exchange_rate_to": ("exchange_rate_to", "fx_target_currency", "汇率目标货币"),
    "exchange_rate_date": ("exchange_rate_date", "fx_rate_date", "汇率日期"),
    "exchange_rate_source": ("exchange_rate_source", "fx_source", "汇率来源"),
    **{field: (field,) for field in LICENSING_FIELDS},
}

PRICE_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("date", "trade_date", "trading_date", "obs_date", "日期", "交易日期"),
    "ticker": ("ticker", "symbol", "code", "stock_code", "股票代码", "证券代码"),
    "open": ("open", "open_price", "开盘价", "开盘"),
    "high": ("high", "high_price", "最高价", "最高"),
    "low": ("low", "low_price", "最低价", "最低"),
    "close": ("close", "close_price", "closing_price", "price", "收盘价", "收盘"),
    "adjusted_close": (
        "adjusted_close", "adj_close", "adj close", "adjusted close", "adjclose",
        "复权收盘价", "调整后收盘价", "前复权收盘价",
    ),
    "volume": ("volume", "vol", "成交量"),
    "currency": ("currency", "trading_currency", "price_currency", "货币", "币种", "交易货币"),
    "source": ("source", "data_source", "vendor", "来源", "数据来源"),
    "adjustment_method": ("adjustment_method", "adjusted_method", "adjustment", "复权方式"),
    **{field: (field,) for field in LICENSING_FIELDS},
}

_FILE_EXTENSIONS = (".csv", ".xlsx", ".xlsm", ".json")


def _norm_key(key: Any) -> str:
    text = str(key).replace("\ufeff", "").strip().lower()
    return "_".join(text.split())


def _canonicalize_row(row: dict[str, Any], aliases: dict[str, tuple[str, ...]]) -> dict[str, Any]:
    reverse: dict[str, str] = {}
    for canonical, names in aliases.items():
        for name in names:
            reverse.setdefault(_norm_key(name), canonical)
    canonical_row: dict[str, Any] = {}
    for key, value in row.items():
        if key is None:
            continue
        canonical = reverse.get(_norm_key(key))
        if canonical is None:
            continue
        if canonical not in canonical_row or canonical_row[canonical] in (None, ""):
            canonical_row[canonical] = value
    return canonical_row


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_number(value: Any) -> tuple[float | None, str | None]:
    """Parse a numeric cell; return (value, error_message)."""
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, "boolean value is not a number"
    if isinstance(value, (int, float)):
        number = float(value)
        return (number, None) if math.isfinite(number) else (None, "non-finite number")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, None
        cleaned = text.replace(",", "").replace(" ", "")
        try:
            number = float(cleaned)
        except ValueError:
            return None, f"invalid number {value!r}"
        return (number, None) if math.isfinite(number) else (None, "non-finite number")
    return None, f"unsupported value type {type(value).__name__}"


def _numeric_field(
    row: dict[str, Any],
    key: str,
    field_name: str,
    issues: list[dict[str, Any]],
    *,
    scope: str,
    severity: str = "error",
    ticker: str | None = None,
) -> float | None:
    number, error = parse_number(row.get(key))
    if error:
        issues.append(issue(
            "invalid_number",
            f"Field '{field_name}' could not be parsed: {error}.",
            severity=severity,
            scope=scope,
            ticker=ticker,
            field=field_name,
            details={"raw_value": row.get(key)},
        ))
    return number


def _read_text(path: pathlib.Path) -> str:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DataLoadError(f"Could not read file '{path}': {exc}", code="file_read_error") from exc
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DataLoadError(
        f"File '{path.name}' is not valid UTF-8 or GB18030 text.",
        code="encoding_error",
    )


def _rows_from_matrix(matrix: list[list[Any]], source_name: str) -> list[dict[str, Any]]:
    non_empty = [
        [("" if cell is None else cell) for cell in row]
        for row in matrix
        if any(cell is not None and str(cell).strip() != "" for cell in row)
    ]
    if not non_empty:
        raise DataLoadError(f"'{source_name}' contains no data rows.", code="empty_input")
    header = [str(cell).strip() if cell is not None else "" for cell in non_empty[0]]
    rows: list[dict[str, Any]] = []
    for values in non_empty[1:]:
        record: dict[str, Any] = {}
        for index, name in enumerate(header):
            if not name:
                continue
            record[name] = values[index] if index < len(values) else None
        rows.append(record)
    return rows


def _parse_csv_text(text: str, source_name: str) -> list[dict[str, Any]]:
    if not text.strip():
        raise DataLoadError(f"CSV file '{source_name}' is empty.", code="empty_input")
    sample = text[:4096]
    delimiter = ","
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        pass
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    matrix = [row for row in reader]
    return _rows_from_matrix(matrix, source_name)


def _xlsx_tables(path: pathlib.Path):
    try:
        from financial_statement_analyzer.parsers.excel_parser import parse_xlsx  # type: ignore

        return parse_xlsx(path).tables
    except ImportError:
        scripts_root = pathlib.Path(__file__).resolve().parents[4]
        candidate = scripts_root / "financial-statement-analyzer" / "scripts"
        if candidate.is_dir() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        try:
            from financial_statement_analyzer.parsers.excel_parser import parse_xlsx  # type: ignore

            return parse_xlsx(path).tables
        except ImportError as exc:
            raise DataLoadError(
                "Excel input requires the Financial Statement Analyzer package.",
                code="xlsx_reader_unavailable",
                hint="Add skills/financial-statement-analyzer/scripts to PYTHONPATH or convert the file to CSV.",
            ) from exc
    except Exception as exc:
        upstream = exc.to_dict() if hasattr(exc, "to_dict") else {"message": str(exc)}
        raise DataLoadError(
            f"Could not read Excel workbook '{path.name}': {upstream.get('message', str(exc))}",
            code="xlsx_read_error",
            hint="Ensure the file is a valid .xlsx workbook or convert it to CSV.",
        ) from exc


def load_rows_from_path(path: pathlib.Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load raw record rows from a local CSV, XLSX or JSON file."""
    if not path.is_file():
        raise DataLoadError(
            f"Input file not found: {path}",
            code="file_not_found",
            details={"path": str(path)},
        )
    suffix = path.suffix.lower()
    meta: dict[str, Any] = {"file_name": path.name, "file_format": suffix.lstrip(".")}
    if suffix == ".csv":
        return _parse_csv_text(_read_text(path), path.name), meta
    if suffix == ".json":
        text = _read_text(path)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DataLoadError(f"Could not parse JSON file '{path.name}': {exc}", code="json_read_error") from exc
        return _rows_from_json_payload(payload, meta, path.name)
    if suffix in (".xlsx", ".xlsm"):
        tables = _xlsx_tables(path)
        for table in tables:
            try:
                return _rows_from_matrix(table.rows, path.name), meta
            except DataLoadError:
                continue
        raise DataLoadError(f"Excel workbook '{path.name}' contains no data rows.", code="empty_input")
    raise DataLoadError(
        f"Unsupported file format '{suffix or path.name}'. Supported formats: CSV, XLSX, JSON.",
        code="unsupported_format",
        hint="Convert the file to CSV, XLSX or JSON before loading.",
    )


def _rows_from_json_payload(payload: Any, meta: dict[str, Any], source_name: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if isinstance(payload, list):
        rows = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                raise DataLoadError(f"JSON record at index {index} in '{source_name}' must be an object.", code="invalid_json_rows")
            rows.append(dict(item))
        return rows, meta
    if isinstance(payload, dict):
        for key in ("rows", "records", "data"):
            if isinstance(payload.get(key), list):
                for container_key, value in payload.items():
                    if container_key != key and container_key not in ("rows", "records", "data"):
                        if isinstance(value, (str, int, float, bool)) or value is None:
                            meta[container_key] = value
                        elif isinstance(value, dict):
                            meta[container_key] = value
                rows = []
                for index, item in enumerate(payload[key]):
                    if not isinstance(item, dict):
                        raise DataLoadError(f"JSON record at index {index} in '{source_name}' must be an object.", code="invalid_json_rows")
                    rows.append(dict(item))
                return rows, meta
        return [dict(payload)], meta
    raise DataLoadError(
        f"JSON input '{source_name}' must be an object or a list of objects.",
        code="invalid_json_rows",
    )


def _is_path_like(source: Any) -> bool:
    if isinstance(source, pathlib.Path):
        return True
    if not isinstance(source, str):
        return False
    text = source.strip()
    if not text:
        return False
    if text.startswith("[") or text.startswith("{"):
        return False
    return True


def load_rows(source: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load raw record rows from a path, JSON text, list or wrapper mapping."""
    if isinstance(source, (str, pathlib.Path)):
        if _is_path_like(source):
            return load_rows_from_path(pathlib.Path(source))
        payload = json.loads(source)
        return _rows_from_json_payload(payload, {"file_name": None, "file_format": "json"}, "inline JSON")
    if isinstance(source, list):
        rows = []
        for index, item in enumerate(source):
            if not isinstance(item, dict):
                raise DataLoadError(f"Record at index {index} must be an object.", code="invalid_rows")
            rows.append(dict(item))
        return rows, {"file_name": None, "file_format": "memory"}
    if isinstance(source, dict):
        for key in ("rows", "records", "data"):
            if isinstance(source.get(key), list):
                meta = {k: v for k, v in source.items() if k not in ("rows", "records", "data")}
                return load_rows(source[key])[0], meta
        return [dict(source)], {"file_name": None, "file_format": "memory"}
    raise DataLoadError(
        f"Unsupported record source of type {type(source).__name__}.",
        code="invalid_source",
    )


# ---------------------------------------------------------------------------
# Market snapshots
# ---------------------------------------------------------------------------

def _extract_licensing(container: dict[str, Any], raw: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for source in (container, raw or {}):
        for key in ("licensing", "licensing_metadata"):
            nested = source.get(key)
            if isinstance(nested, dict):
                for field in LICENSING_FIELDS:
                    if field in nested and nested[field] not in (None, "") and field not in result:
                        result[field] = nested[field]
        for field in LICENSING_FIELDS:
            if field in source and source[field] not in (None, "") and field not in result:
                result[field] = source[field]
    return result


def _canonical_snapshot(row: dict[str, Any], default_ticker: str | None = None) -> dict[str, Any]:
    c = _canonicalize_row(row, SNAPSHOT_ALIASES)
    issues: list[dict[str, Any]] = []
    raw_ticker = c.get("ticker") if c.get("ticker") not in (None, "") else default_ticker
    snapshot: dict[str, Any] = {
        "ticker_raw": raw_ticker,
        "company_name": _text(c.get("company_name")),
        "market": _text(c.get("market")),
        "observation_date": _text(c.get("observation_date")),
        "price": _numeric_field(c, "price", "price", issues, scope="market_snapshot"),
        "currency": _text(c.get("currency")),
        "shares_outstanding": _numeric_field(c, "shares_outstanding", "shares_outstanding", issues, scope="market_snapshot", severity="warning"),
        "share_class": _text(c.get("share_class")),
        "market_cap_provided": _numeric_field(c, "market_cap", "market_cap", issues, scope="market_snapshot", severity="warning"),
        "source": _text(c.get("source")),
        "data_timestamp": _text(c.get("data_timestamp")),
        "forward_eps": _numeric_field(c, "forward_eps", "forward_eps", issues, scope="market_snapshot", severity="warning"),
        "forward_eps_period": _text(c.get("forward_eps_period")),
        "forward_eps_source": _text(c.get("forward_eps_source")),
        "exchange_rate": _numeric_field(c, "exchange_rate", "exchange_rate", issues, scope="market_snapshot", severity="warning"),
        "exchange_rate_to": _text(c.get("exchange_rate_to")),
        "exchange_rate_date": _text(c.get("exchange_rate_date")),
        "exchange_rate_source": _text(c.get("exchange_rate_source")),
        "licensing": _extract_licensing(c, row),
        "issues": issues,
    }
    return snapshot


def _snapshots_from_payload(payload: Any, default_ticker: str | None = None) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        snapshots: list[dict[str, Any]] = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                raise DataLoadError(f"Snapshot at index {index} must be an object.", code="invalid_snapshot")
            snapshots.append(_canonical_snapshot(item, default_ticker=default_ticker))
        return snapshots
    if isinstance(payload, dict):
        if any(key in payload for key in ("rows", "records", "data")):
            rows, _meta = load_rows(payload)
            return [_canonical_snapshot(row, default_ticker=default_ticker) for row in rows]
        ticker_keys = {"ticker", "symbol", "code", "stock_code", "ticker_symbol"}
        snapshot_alias_keys = {alias for names in SNAPSHOT_ALIASES.values() for alias in names}
        has_snapshot_key = any(_norm_key(key) in snapshot_alias_keys for key in payload)
        if not has_snapshot_key:
            snapshots = []
            for key, value in payload.items():
                if not isinstance(value, dict):
                    raise DataLoadError(f"Snapshot for '{key}' must be an object.", code="invalid_snapshot")
                has_own_ticker = any(_norm_key(k) in ticker_keys for k in value)
                snapshots.append(_canonical_snapshot(value, default_ticker=None if has_own_ticker else key))
            return snapshots
        return [_canonical_snapshot(payload, default_ticker=default_ticker)]
    raise DataLoadError(
        "Snapshots must be an object, a list of records or a local CSV/XLSX/JSON file.",
        code="invalid_snapshot",
    )


def load_snapshots(source: Any, *, default_ticker: str | None = None) -> list[dict[str, Any]]:
    """Load market snapshots from rows, a single object or a ticker-keyed mapping."""
    if source is None:
        return []
    if isinstance(source, dict):
        return _snapshots_from_payload(source, default_ticker)
    if isinstance(source, str) and not _is_path_like(source):
        try:
            payload = json.loads(source)
        except json.JSONDecodeError as exc:
            raise DataLoadError(f"Could not parse inline JSON snapshots: {exc}", code="json_read_error") from exc
        return _snapshots_from_payload(payload, default_ticker)
    if isinstance(source, (str, pathlib.Path)):
        path = pathlib.Path(source)
        if not path.is_file():
            raise DataLoadError(f"Input file not found: {path}", code="file_not_found", details={"path": str(path)})
        if path.suffix.lower() == ".json":
            try:
                payload = json.loads(_read_text(path))
            except json.JSONDecodeError as exc:
                raise DataLoadError(f"Could not parse JSON file '{path.name}': {exc}", code="json_read_error") from exc
            return _snapshots_from_payload(payload, default_ticker)
        rows, _meta = load_rows_from_path(path)
        return [_canonical_snapshot(row, default_ticker=default_ticker) for row in rows]
    rows, _meta = load_rows(source)
    return [_canonical_snapshot(row, default_ticker=default_ticker) for row in rows]


# ---------------------------------------------------------------------------
# Historical price rows
# ---------------------------------------------------------------------------

def _metadata_scalar(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _metadata_source(meta_raw: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    if "source" in meta_raw and _text(meta_raw.get("source")):
        metadata["source"] = _text(meta_raw.get("source"))
    if "data_source" in meta_raw and _text(meta_raw.get("data_source")):
        metadata["source"] = metadata.get("source") or _text(meta_raw.get("data_source"))
    if "currency" in meta_raw and _text(meta_raw.get("currency")):
        metadata["currency"] = _text(meta_raw.get("currency"))
    if "ticker" in meta_raw and _text(meta_raw.get("ticker")):
        metadata["ticker"] = _text(meta_raw.get("ticker"))
    if "adjustment_method" in meta_raw and _text(meta_raw.get("adjustment_method")):
        metadata["adjustment_method"] = _text(meta_raw.get("adjustment_method"))
    if "data_timestamp" in meta_raw and _text(meta_raw.get("data_timestamp")):
        metadata["data_timestamp"] = _text(meta_raw.get("data_timestamp"))
    metadata["licensing"] = _extract_licensing(meta_raw)
    return metadata


def load_price_rows(
    source: Any,
    *,
    ticker: str | None = None,
    default_currency: str | None = None,
) -> dict[str, Any]:
    """Load and normalize a historical price series for local analysis.

    Structural problems (missing file, unsupported format) raise
    ``DataLoadError``. Row-level problems are returned as structured issues;
    any issue with severity ``error`` makes the series invalid for analysis.
    """
    meta_raw: dict[str, Any] = {}
    if isinstance(source, dict) and any(isinstance(source.get(k), list) for k in ("rows", "records", "data")):
        meta_raw = {k: v for k, v in source.items() if k not in ("rows", "records", "data")}
        raw_rows = next(source[k] for k in ("rows", "records", "data") if isinstance(source.get(k), list))
        if not all(isinstance(item, dict) for item in raw_rows):
            raise DataLoadError("Every price record must be an object.", code="invalid_rows")
        raw_rows = [dict(item) for item in raw_rows]
        meta = {"file_name": None, "file_format": "memory"}
    elif isinstance(source, (str, pathlib.Path)) and _is_path_like(source):
        raw_rows, meta = load_rows_from_path(pathlib.Path(source))
    elif isinstance(source, dict):
        raw_rows, meta = [dict(source)], {"file_name": None, "file_format": "memory"}
    else:
        raw_rows, meta = load_rows(source)

    meta.update(_metadata_source({**meta, **meta_raw}))
    issues: list[dict[str, Any]] = []
    requested_ticker = normalize_ticker(ticker)["normalized"] if ticker else None

    rows: list[dict[str, Any]] = []
    inferred_tickers: set[str] = set()
    row_sources: set[str] = set()
    row_currencies: set[str] = set()
    row_adjustment_methods: set[str] = set()
    row_licensing: dict[str, Any] = {}
    missing_close_count = 0
    missing_adjusted_count = 0
    any_adjusted_column = any(
        _norm_key(key) in {alias for alias in PRICE_ALIASES["adjusted_close"]} for row in raw_rows for key in row
    )
    missing_ticker_rows = 0

    for index, raw_row in enumerate(raw_rows):
        c = _canonicalize_row(raw_row, PRICE_ALIASES)

        # Ticker
        row_ticker = requested_ticker
        raw_ticker = _text(c.get("ticker"))
        if raw_ticker:
            try:
                normalized = normalize_ticker(raw_ticker)
            except InputValidationError as exc:
                issues.append(issue(
                    "invalid_ticker", f"Row {index + 1}: {exc.message}", severity="error",
                    scope="price_history", ticker=requested_ticker, field="ticker",
                    details={"row": index + 1, "value": raw_ticker},
                ))
                continue
            inferred_tickers.add(normalized["normalized"])
            if requested_ticker and normalized["normalized"] != requested_ticker:
                issues.append(issue(
                    "ticker_mismatch",
                    f"Row {index + 1}: ticker '{raw_ticker}' ({normalized['normalized']}) does not match requested ticker '{requested_ticker}'.",
                    severity="error", scope="price_history", ticker=requested_ticker, field="ticker",
                    details={"row": index + 1, "value": raw_ticker},
                ))
                continue
            row_ticker = normalized["normalized"]
        else:
            missing_ticker_rows += 1

        # Date
        try:
            date_iso = parse_date(c.get("date"), field="date").isoformat()
        except InputValidationError as exc:
            issues.append(issue(
                "invalid_date", f"Row {index + 1}: {exc.message}", severity="error",
                scope="price_history", ticker=requested_ticker, field="date",
                details={"row": index + 1, "value": c.get("date")},
            ))
            continue

        # Prices and volume
        row_ok = True
        prices: dict[str, float | None] = {}
        for key in ("open", "high", "low", "close", "adjusted_close"):
            number, error = parse_number(c.get(key))
            if error:
                severity = "error" if key in ("close", "adjusted_close") else "warning"
                issues.append(issue(
                    "invalid_number", f"Row {index + 1}: field '{key}' could not be parsed: {error}.",
                    severity=severity, scope="price_history", ticker=requested_ticker, field=key,
                    details={"row": index + 1, "value": c.get(key)},
                ))
                if severity == "error":
                    row_ok = False
            if number is not None and key in ("close", "adjusted_close") and number <= 0:
                issues.append(issue(
                    "non_positive_price", f"Row {index + 1}: field '{key}' must be strictly positive, got {number}.",
                    severity="error", scope="price_history", ticker=requested_ticker, field=key,
                    details={"row": index + 1, "value": number},
                ))
                row_ok = False
            prices[key] = number
        volume, volume_error = parse_number(c.get("volume"))
        if volume_error:
            issues.append(issue(
                "invalid_number", f"Row {index + 1}: field 'volume' could not be parsed: {volume_error}.",
                severity="warning", scope="price_history", ticker=requested_ticker, field="volume",
                details={"row": index + 1, "value": c.get("volume")},
            ))
        if not row_ok:
            continue

        if prices["close"] is None:
            missing_close_count += 1
        if any_adjusted_column and prices["adjusted_close"] is None:
            missing_adjusted_count += 1

        # Currency
        currency: str | None = None
        raw_currency = _text(c.get("currency")) or meta.get("currency") or default_currency
        if raw_currency:
            try:
                currency = normalize_currency(raw_currency)
            except InputValidationError as exc:
                issues.append(issue(
                    "invalid_currency", f"Row {index + 1}: {exc.message}", severity="error",
                    scope="price_history", ticker=requested_ticker, field="currency",
                    details={"row": index + 1, "value": raw_currency},
                ))
                continue
            row_currencies.add(currency)
        elif row_ticker and "missing_currency" not in {item["code"] for item in issues}:
            issues.append(issue(
                "missing_currency",
                "Price rows do not specify currency; currency-dependent context is marked unknown.",
                severity="warning", scope="price_history", ticker=requested_ticker, field="currency",
            ))

        source_name = _text(c.get("source"))
        if source_name:
            row_sources.add(source_name)
        adjustment_method = _text(c.get("adjustment_method"))
        if adjustment_method:
            row_adjustment_methods.add(adjustment_method)
        row_licensing.update(_extract_licensing(c, raw_row))

        rows.append({
            "row_index": index + 1,
            "ticker": row_ticker,
            "date": date_iso,
            "open": prices["open"],
            "high": prices["high"],
            "low": prices["low"],
            "close": prices["close"],
            "adjusted_close": prices["adjusted_close"],
            "volume": volume,
            "currency": currency,
            "source": source_name,
            "adjustment_method": adjustment_method,
        })

    if requested_ticker is None:
        if len(inferred_tickers) == 1:
            ticker_label = next(iter(inferred_tickers))
        elif not inferred_tickers:
            meta_ticker = _text(meta.get("ticker"))
            if meta_ticker:
                try:
                    ticker_label = normalize_ticker(meta_ticker)["normalized"]
                except InputValidationError:
                    ticker_label = "BENCHMARK"
            else:
                ticker_label = "BENCHMARK"
                issues.append(issue(
                    "missing_ticker",
                    "Price rows contain no ticker column; the series is labelled 'BENCHMARK'.",
                    severity="warning", scope="price_history", ticker=None, field="ticker",
                ))
        else:
            ticker_label = "BENCHMARK"
            issues.append(issue(
                "ticker_mismatch",
                f"Benchmark price rows contain multiple tickers: {', '.join(sorted(inferred_tickers))}.",
                severity="error", scope="price_history", ticker=None, field="ticker",
            ))
    else:
        ticker_label = requested_ticker
        if missing_ticker_rows:
            issues.append(issue(
                "ticker_filled",
                f"{missing_ticker_rows} price row(s) had no ticker; ticker '{requested_ticker}' was filled from the mapping key.",
                severity="warning", scope="price_history", ticker=requested_ticker, field="ticker",
                details={"rows": missing_ticker_rows},
            ))

    # Sorting and duplicates
    sorted_rows = sorted(rows, key=lambda row: row["date"])
    if [row["date"] for row in rows] != [row["date"] for row in sorted_rows]:
        issues.append(issue(
            "unsorted_rows",
            "Price rows were not sorted chronologically; they were sorted by date.",
            severity="warning", scope="price_history", ticker=ticker_label,
        ))
    deduped: list[dict[str, Any]] = []
    by_date: dict[str, list[dict[str, Any]]] = {}
    for row in sorted_rows:
        by_date.setdefault(row["date"], []).append(row)
    for date_iso in sorted(by_date):
        candidates = by_date[date_iso]
        if len(candidates) == 1:
            deduped.append(candidates[0])
            continue
        signature = {
            (row["close"], row["adjusted_close"], row["volume"]) for row in candidates
        }
        if len(signature) == 1:
            issues.append(issue(
                "duplicate_date_deduplicated",
                f"Duplicate identical rows for {date_iso} were reduced to one observation.",
                severity="warning", scope="price_history", ticker=ticker_label, field="date",
                details={"date": date_iso, "rows": len(candidates)},
            ))
            deduped.append(candidates[0])
        else:
            issues.append(issue(
                "conflicting_duplicate_date",
                f"Conflicting duplicate rows for {date_iso}; the series cannot be used without correction.",
                severity="error", scope="price_history", ticker=ticker_label, field="date",
                details={"date": date_iso, "rows": len(candidates)},
            ))
            deduped.append(candidates[0])

    if len(row_currencies) > 1:
        issues.append(issue(
            "mixed_currency",
            f"Price series contains multiple trading currencies ({', '.join(sorted(row_currencies))}); returns cannot be computed consistently.",
            severity="error", scope="price_history", ticker=ticker_label, field="currency",
        ))
    final_currency = next(iter(row_currencies)) if len(row_currencies) == 1 else None

    if missing_close_count:
        issues.append(issue(
            "missing_price_skipped",
            f"{missing_close_count} row(s) have no usable close price; those dates are omitted from return calculations without forward-filling.",
            severity="warning", scope="price_history", ticker=ticker_label, field="close",
            details={"count": missing_close_count},
        ))
    if missing_adjusted_count:
        issues.append(issue(
            "missing_adjusted_close",
            f"{missing_adjusted_count} row(s) have no adjusted close value.",
            severity="warning", scope="price_history", ticker=ticker_label, field="adjusted_close",
            details={"count": missing_adjusted_count},
        ))

    source_value = meta.get("source") or (next(iter(row_sources)) if len(row_sources) == 1 else None)
    if len(row_sources) > 1:
        source_value = "mixed: " + ", ".join(sorted(row_sources))
    if not source_value:
        source_value = "unknown"
    licensing = dict(meta.get("licensing") or {})
    if not licensing and row_licensing:
        licensing = row_licensing
    metadata_out = {
        "ticker": ticker_label,
        "file_name": meta.get("file_name"),
        "file_format": meta.get("file_format"),
        "source": source_value,
        "sources": sorted(row_sources) if row_sources else [],
        "currency": final_currency,
        "adjustment_method": meta.get("adjustment_method") or (
            next(iter(row_adjustment_methods)) if len(row_adjustment_methods) == 1 else None
        ),
        "data_timestamp": meta.get("data_timestamp"),
        "licensing": licensing,
        "row_count": len(raw_rows),
        "observation_count": len(deduped),
        "status": "invalid_input" if any(item["severity"] == "error" for item in issues) else "ok",
    }
    return {"rows": deduped, "metadata": metadata_out, "issues": issues}
