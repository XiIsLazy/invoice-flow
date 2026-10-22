from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .fields import DATE_FIELDS, EXPECTED_HEADERS, HEADER_ALIASES, IGNORED_HEADERS, NUMBER_FIELDS, TEXT_FIELDS
from .models import ParsedLine, ParsedWorkbook


class WorkbookFormatError(ValueError):
    """Raised when a workbook does not match the tax export structure."""


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    value = str(value).strip()
    return value or None


def _number(value: Any) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise InvalidOperation
    if isinstance(value, str):
        value = value.strip().replace(",", "")
    number = Decimal(str(value))
    if not number.is_finite():
        raise InvalidOperation
    return number


def _datetime(value: Any) -> datetime | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError as exc:
        raise ValueError(text) from exc


def parse_workbook(path: str | Path) -> ParsedWorkbook:
    workbook_path = Path(path)
    try:
        workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    except Exception as exc:
        raise WorkbookFormatError(f"无法打开Excel：{exc}") from exc
    try:
        sheet, header_row, positions = _select_invoice_sheet(workbook)

        lines: list[ParsedLine] = []
        for excel_row, row in enumerate(
            sheet.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1
        ):
            if not any(value is not None and str(value).strip() for value in row):
                continue
            values: dict[str, Any] = {}
            invalid: set[str] = set()
            for header in EXPECTED_HEADERS:
                raw = row[positions[header]] if positions[header] < len(row) else None
                try:
                    if header in NUMBER_FIELDS:
                        values[header] = _number(raw)
                    elif header in DATE_FIELDS:
                        values[header] = _datetime(raw)
                    elif header in TEXT_FIELDS:
                        values[header] = _text(raw)
                    else:
                        values[header] = raw
                except (InvalidOperation, ValueError, TypeError):
                    values[header] = None
                    invalid.add(header)
            lines.append(ParsedLine(excel_row=excel_row, values=values, invalid_fields=invalid))

        if not lines:
            raise WorkbookFormatError(f"工作表“{sheet.title}”没有发票明细")
        # A real tax export can contain invoices belonging to more than one buyer.
        # Buyer eligibility is therefore checked per invoice after grouping, rather
        # than rejecting the whole workbook here. Empty buyer names are retained so
        # the affected invoice can be written to the filtered-detail form.
        buyers = tuple(sorted({line.buyer_name for line in lines if line.buyer_name}))
        return ParsedWorkbook(path=workbook_path, lines=lines, buyer_names=buyers)
    finally:
        workbook.close()


def _select_invoice_sheet(workbook: Any) -> tuple[Any, int, dict[str, int]]:
    """Identify a detail sheet from its headers, never from invoice values."""
    candidates: list[tuple[Any, int, dict[str, int]]] = []
    best_missing = list(EXPECTED_HEADERS)
    best_label = ""
    duplicate_errors: list[str] = []
    for sheet in workbook.worksheets:
        for row_number, row in enumerate(sheet.iter_rows(max_row=20, values_only=True), start=1):
            positions: dict[str, int] = {}
            duplicates: set[str] = set()
            for index, raw_header in enumerate(row):
                header = _text(raw_header)
                if not header or header in IGNORED_HEADERS:
                    continue
                canonical = HEADER_ALIASES.get(header, header)
                if canonical not in EXPECTED_HEADERS:
                    continue
                if canonical in positions:
                    duplicates.add(canonical)
                positions[canonical] = index
            missing = [header for header in EXPECTED_HEADERS if header not in positions]
            if len(missing) < len(best_missing):
                best_missing = missing
                best_label = f"工作表“{sheet.title}”第{row_number}行："
            if not missing:
                if duplicates:
                    duplicate_errors.append(
                        f"工作表“{sheet.title}”第{row_number}行表头重复：" + "、".join(sorted(duplicates))
                    )
                else:
                    candidates.append((sheet, row_number, positions))
                break
    preferred = [candidate for candidate in candidates if candidate[0].title == "信息汇总表"]
    if preferred:
        return preferred[0]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise WorkbookFormatError(
            "多个工作表符合发票明细表头，无法确定读取对象："
            + "、".join(candidate[0].title for candidate in candidates)
        )
    if duplicate_errors:
        raise WorkbookFormatError("；".join(duplicate_errors))
    raise WorkbookFormatError(
        "未找到符合发票明细结构的工作表（检查各表前20行）。"
        + best_label + "缺少表头：" + "、".join(best_missing)
    )
