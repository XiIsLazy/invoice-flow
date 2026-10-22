from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from .cleaner import numbered, extract_chinese_name
from .fields import CLEAN, CONTROL, DUPLICATE_REASON_FIELD, FILTER_REASON_FIELD, SOURCE_TO_WIDGET
from .models import CleanedLine, ParsedLine


def _json_value(value: object) -> object:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value


def _put(target: dict[str, Any], field: str, value: object) -> None:
    if value is not None:
        target[field] = {"value": _json_value(value)}


def source_payload(line: ParsedLine) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for source_name, widget_id in SOURCE_TO_WIDGET.items():
        _put(result, widget_id, line.values.get(source_name))
    return result


def control_payload(
    line: ParsedLine,
    *,
    task_id: str,
    batch_id: str,
    file_order: int,
    filename: str,
    invoice_line_order: int,
    business_key: str,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    values = {
        CONTROL["task_id"]: task_id,
        CONTROL["batch_id"]: batch_id,
        CONTROL["file_order"]: file_order,
        CONTROL["filename"]: filename,
        CONTROL["excel_row"]: line.excel_row,
        CONTROL["invoice_line_order"]: invoice_line_order,
        CONTROL["business_key"]: business_key,
    }
    for field, value in values.items():
        _put(result, field, value)
    return result


def cleaned_payload(cleaned: CleanedLine, *, include_match_status: bool) -> dict[str, Any]:
    result: dict[str, Any] = {}
    values = {
        CONTROL["clean_result"]: cleaned.clean_result,
        CONTROL["clean_alert"]: numbered(cleaned.alerts),
        CONTROL["info"]: numbered(cleaned.information),
        CLEAN["chinese_name"]: cleaned.chinese_name,
        CLEAN["tax_inclusive_unit_price"]: cleaned.tax_inclusive_unit_price,
        CLEAN["sales_contracts"]: "、".join(cleaned.sales_contracts),
        CLEAN["purchase_contracts"]: "、".join(cleaned.purchase_contracts),
        CLEAN["sales_contract_count"]: len(cleaned.sales_contracts),
        CLEAN["purchase_contract_count"]: len(cleaned.purchase_contracts),
        CLEAN["remark_check"]: cleaned.remark_check,
    }
    if include_match_status:
        values[CONTROL["match_status"]] = "待匹配"
    for field, value in values.items():
        _put(result, field, value)
    return result


def formal_record(
    cleaned: CleanedLine, *, task_id: str, batch_id: str, file_order: int, filename: str
) -> dict[str, Any]:
    result = source_payload(cleaned.parsed)
    result.update(
        control_payload(
            cleaned.parsed,
            task_id=task_id,
            batch_id=batch_id,
            file_order=file_order,
            filename=filename,
            invoice_line_order=cleaned.invoice_line_order,
            business_key=cleaned.business_key,
        )
    )
    result.update(cleaned_payload(cleaned, include_match_status=True))
    return result


def duplicate_record(
    cleaned: CleanedLine,
    *,
    task_id: str,
    batch_id: str,
    file_order: int,
    filename: str,
    reason: str,
) -> dict[str, Any]:
    result = formal_record(
        cleaned, task_id=task_id, batch_id=batch_id, file_order=file_order, filename=filename
    )
    result.pop(CONTROL["match_status"], None)
    _put(result, DUPLICATE_REASON_FIELD, reason)
    return result


def filtered_record(
    line: ParsedLine,
    *,
    task_id: str,
    batch_id: str,
    file_order: int,
    filename: str,
    invoice_line_order: int,
    business_key: str,
    reason: str,
) -> dict[str, Any]:
    result = source_payload(line)
    result.update(
        control_payload(
            line,
            task_id=task_id,
            batch_id=batch_id,
            file_order=file_order,
            filename=filename,
            invoice_line_order=invoice_line_order,
            business_key=business_key,
        )
    )
    _put(result, FILTER_REASON_FIELD, reason)
    _put(result, CLEAN["chinese_name"], extract_chinese_name(line.values.get("货物或应税劳务名称")))
    return result
