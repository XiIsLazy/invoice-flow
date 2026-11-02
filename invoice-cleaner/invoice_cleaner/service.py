from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from .classifier import classify_invoices
from .cleaner import clean_line, make_business_key
from .downloader import clear_temp_dir, download_attachment
from .downstream import notify_downstream
from .excel_parser import parse_workbook
from .fields import (
    APP_ID,
    BUYER_COMPANY_FORM_ID,
    BUYER_COMPANY_NAME_FIELD,
    CONTROL,
    DETAIL_FORM_ID,
    DUPLICATE_FORM_ID,
    FILE_RESULT,
    FILTERED_FORM_ID,
    INTERNAL_COMPANY_FORM_ID,
    INTERNAL_COMPANY_NAME_FIELD,
    SOURCE_TO_WIDGET,
    SUPPLIER_ARCHIVE_FORM_ID,
    SUPPLIER_NAME_FIELD,
    TASK,
    TASK_FORM_ID,
)
from .jdy_client import JiandaoyunClient, and_filter, eq_filter, in_filter
from .mapper import duplicate_record, filtered_record, formal_record
from .models import Attachment, FileCounters, FileProcessResult, ParsedLine
from .reference_names import load_reference_names
from .settings import Settings

LOGGER = logging.getLogger(__name__)
SHANGHAI = ZoneInfo("Asia/Shanghai")
FINAL_FILE_STATUSES = {"成功", "重复文件", "失败"}


def _now() -> str:
    return datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")


def _value(record: dict[str, Any], field: str, default: Any = None) -> Any:
    value = record.get(field, default)
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def _wrap(value: object) -> dict[str, object]:
    return {"value": value}


def _attachment_id(item: dict[str, Any]) -> str:
    value = item.get("_id") or item.get("id") or item.get("key")
    if value:
        return str(value)
    return uuid.uuid5(uuid.NAMESPACE_URL, str(item.get("url", ""))).hex


def extract_attachments(task_record: dict[str, Any]) -> list[Attachment]:
    attachments: list[Attachment] = []
    for group_name, field in (("发票（1-10）", TASK["attachments_1_10"]), ("发票（11-20）", TASK["attachments_11_20"])):
        raw_items = _value(task_record, field, []) or []
        if not isinstance(raw_items, list):
            raise ValueError(f"{group_name}附件数据格式错误")
        for item in raw_items:
            if not isinstance(item, dict):
                raise ValueError(f"{group_name}包含无法识别的附件")
            attachments.append(
                Attachment(
                    order=len(attachments) + 1,
                    group=group_name,
                    file_id=_attachment_id(item),
                    name=str(item.get("name") or "").strip(),
                    url=str(item.get("url") or "").strip(),
                    size=int(item["size"]) if item.get("size") is not None else None,
                )
            )
    if not attachments:
        raise ValueError("没有可处理的发票附件")
    if len(attachments) > 20:
        raise ValueError("附件总数超过20个")
    return attachments


def _empty_result(attachment: Attachment) -> FileProcessResult:
    return FileProcessResult(attachment=attachment, status="待处理", summary="尚未处理")


def _result_from_subrow(row: dict[str, Any], attachment: Attachment) -> FileProcessResult:
    counters = FileCounters(
        invoice_total=int(_value(row, FILE_RESULT["invoice_total"], 0) or 0),
        invoice_new=int(_value(row, FILE_RESULT["invoice_new"], 0) or 0),
        invoice_filtered=int(_value(row, FILE_RESULT["invoice_filtered"], 0) or 0),
        invoice_duplicate=int(_value(row, FILE_RESULT["invoice_duplicate"], 0) or 0),
        line_total=int(_value(row, FILE_RESULT["line_total"], 0) or 0),
        line_new=int(_value(row, FILE_RESULT["line_new"], 0) or 0),
        line_filtered=int(_value(row, FILE_RESULT["line_filtered"], 0) or 0),
        line_duplicate=int(_value(row, FILE_RESULT["line_duplicate"], 0) or 0),
        line_abnormal=int(_value(row, FILE_RESULT["line_abnormal"], 0) or 0),
    )
    result = FileProcessResult(
        attachment=attachment,
        status=str(_value(row, FILE_RESULT["status"], "失败")),
        sha256=str(_value(row, FILE_RESULT["sha256"], "") or ""),
        buyer_name=str(_value(row, FILE_RESULT["buyer_name"], "") or ""),
        counters=counters,
        summary=str(_value(row, FILE_RESULT["summary"], "") or ""),
        started_at=str(_value(row, FILE_RESULT["started_at"], "") or ""),
        completed_at=str(_value(row, FILE_RESULT["completed_at"], "") or ""),
    )
    setattr(result, "_subrow_id", str(row.get("_id") or ""))
    return result


def _subrow_payload(result: FileProcessResult) -> dict[str, Any]:
    counters = result.counters
    values = {
        FILE_RESULT["order"]: result.attachment.order,
        FILE_RESULT["attachment_group"]: result.attachment.group,
        FILE_RESULT["file_id"]: result.attachment.file_id,
        FILE_RESULT["filename"]: result.attachment.name,
        FILE_RESULT["sha256"]: result.sha256,
        FILE_RESULT["buyer_name"]: result.buyer_name,
        FILE_RESULT["status"]: result.status,
        FILE_RESULT["invoice_total"]: counters.invoice_total,
        FILE_RESULT["invoice_new"]: counters.invoice_new,
        FILE_RESULT["invoice_filtered"]: counters.invoice_filtered,
        FILE_RESULT["invoice_duplicate"]: counters.invoice_duplicate,
        FILE_RESULT["line_total"]: counters.line_total,
        FILE_RESULT["line_new"]: counters.line_new,
        FILE_RESULT["line_filtered"]: counters.line_filtered,
        FILE_RESULT["line_duplicate"]: counters.line_duplicate,
        FILE_RESULT["line_abnormal"]: counters.line_abnormal,
        FILE_RESULT["summary"]: result.summary,
        FILE_RESULT["started_at"]: result.started_at,
        FILE_RESULT["completed_at"]: result.completed_at,
    }
    payload = {field: _wrap(value) for field, value in values.items()}
    subrow_id = getattr(result, "_subrow_id", "")
    if subrow_id:
        payload["_id"] = _wrap(subrow_id)
    return payload


def _existing_results(task_record: dict[str, Any], attachments: list[Attachment]) -> list[FileProcessResult]:
    raw_rows = _value(task_record, TASK["file_results"], []) or []
    by_order = {
        int(_value(row, FILE_RESULT["order"], 0) or 0): row
        for row in raw_rows
        if isinstance(row, dict)
    }
    results: list[FileProcessResult] = []
    for attachment in attachments:
        row = by_order.get(attachment.order)
        results.append(_result_from_subrow(row, attachment) if row else _empty_result(attachment))
    return results


def _task_update_payload(
    results: list[FileProcessResult],
    *,
    batch_id: str,
    status: str,
    successful_hashes: set[str],
    downstream_status: str,
    downstream_summary: str,
) -> dict[str, Any]:
    totals = FileCounters()
    for result in results:
        totals.add(result.counters)
    file_success = sum(result.status == "成功" for result in results)
    file_duplicate = sum(result.status == "重复文件" for result in results)
    file_failed = sum(result.status == "失败" and bool(result.completed_at) for result in results)
    summary = (
        f"共{len(results)}个文件：成功{file_success}个，重复{file_duplicate}个，失败{file_failed}个。\n"
        f"发票：原始{totals.invoice_total}张，新增{totals.invoice_new}张，"
        f"过滤{totals.invoice_filtered}张，重复{totals.invoice_duplicate}张。\n"
        f"明细：原始{totals.line_total}条，新增{totals.line_new}条，"
        f"过滤{totals.line_filtered}条，重复{totals.line_duplicate}条，"
        f"清洗异常{totals.line_abnormal}条。"
    )
    values = {
        TASK["status"]: status,
        TASK["batch_id"]: batch_id,
        TASK["successful_hashes"]: "\n".join(sorted(successful_hashes)),
        TASK["file_total"]: len(results),
        TASK["file_success"]: file_success,
        TASK["file_duplicate"]: file_duplicate,
        TASK["file_failed"]: file_failed,
        TASK["invoice_total"]: totals.invoice_total,
        TASK["invoice_new"]: totals.invoice_new,
        TASK["invoice_filtered"]: totals.invoice_filtered,
        TASK["invoice_duplicate"]: totals.invoice_duplicate,
        TASK["line_total"]: totals.line_total,
        TASK["line_new"]: totals.line_new,
        TASK["line_filtered"]: totals.line_filtered,
        TASK["line_duplicate"]: totals.line_duplicate,
        TASK["line_abnormal"]: totals.line_abnormal,
        TASK["summary"]: summary,
        TASK["downstream_status"]: downstream_status,
        TASK["downstream_summary"]: downstream_summary,
        TASK["file_results"]: [_subrow_payload(result) for result in results],
    }
    return {field: _wrap(value) for field, value in values.items()}


def _task_hashes(client: JiandaoyunClient, current_task_id: str) -> set[str]:
    rows = client.list_data(TASK_FORM_ID, fields=[TASK["successful_hashes"]])
    hashes: set[str] = set()
    for row in rows:
        if str(row.get("_id")) == current_task_id:
            continue
        hashes.update(part.strip() for part in str(_value(row, TASK["successful_hashes"], "") or "").splitlines() if part.strip())
    return hashes


def _query_invoice_records(
    client: JiandaoyunClient, entry_id: str, invoice_numbers: set[str], extra_fields: list[str]
) -> list[dict[str, Any]]:
    if not invoice_numbers:
        return []
    result: list[dict[str, Any]] = []
    values = sorted(invoice_numbers)
    for start in range(0, len(values), 1000):
        condition = {"rel": "and", "cond": [in_filter(SOURCE_TO_WIDGET["数电发票号码"], values[start : start + 1000])]}
        result.extend(
            client.list_data(
                entry_id,
                fields=[SOURCE_TO_WIDGET["数电发票号码"], *extra_fields],
                filters=condition,
            )
        )
    return result


def _current_keys(client: JiandaoyunClient, entry_id: str, task_id: str, batch_id: str) -> set[str]:
    rows = client.list_data(
        entry_id,
        fields=[CONTROL["business_key"]],
        filters=and_filter(eq_filter(CONTROL["task_id"], task_id), eq_filter(CONTROL["batch_id"], batch_id)),
    )
    return {str(_value(row, CONTROL["business_key"], "")) for row in rows if _value(row, CONTROL["business_key"])}


def _prior_batch_numbers(client: JiandaoyunClient, task_id: str, batch_id: str, file_order: int) -> set[str]:
    rows = client.list_data(
        DETAIL_FORM_ID,
        fields=[SOURCE_TO_WIDGET["数电发票号码"], CONTROL["file_order"]],
        filters=and_filter(eq_filter(CONTROL["task_id"], task_id), eq_filter(CONTROL["batch_id"], batch_id)),
    )
    return {
        str(_value(row, SOURCE_TO_WIDGET["数电发票号码"]))
        for row in rows
        if _value(row, SOURCE_TO_WIDGET["数电发票号码"])
        and int(_value(row, CONTROL["file_order"], 0) or 0) < file_order
    }


def _line_orders(lines: list[ParsedLine]) -> dict[int, int]:
    counters: defaultdict[str, int] = defaultdict(int)
    result: dict[int, int] = {}
    for line in lines:
        key = line.invoice_number or f"ROW#{line.excel_row}"
        counters[key] += 1
        result[line.excel_row] = counters[key]
    return result


def process_file(
    client: JiandaoyunClient,
    settings: Settings,
    attachment: Attachment,
    *,
    task_id: str,
    batch_id: str,
    buyer_names: frozenset[str],
    supplier_names: frozenset[str],
    historical_hashes: set[str],
    batch_hashes: set[str],
    excluded_product_names: frozenset[str] = frozenset(),
    excluded_seller_names: frozenset[str] = frozenset(),
    excluded_product_keywords: frozenset[str] = frozenset(),
    internal_company_names: frozenset[str] = frozenset(),
) -> FileProcessResult:
    started_at = _now()
    temp_dir = Path("/tmp/invoice-cleaner") / batch_id
    result = FileProcessResult(attachment=attachment, status="失败", started_at=started_at)
    session = requests.Session()
    try:
        path, file_hash = download_attachment(
            session,
            attachment.url,
            attachment.name,
            temp_dir,
            order=attachment.order,
            max_bytes=settings.max_file_bytes,
            timeout=(settings.connect_timeout_seconds, settings.read_timeout_seconds),
        )
        result.sha256 = file_hash
        parsed = parse_workbook(path)
        result.buyer_name = parsed.buyer_name
        duplicate_file = file_hash in historical_hashes or file_hash in batch_hashes
        invoice_numbers = {line.invoice_number for line in parsed.lines if line.invoice_number}
        existing = _query_invoice_records(
            client,
            DETAIL_FORM_ID,
            invoice_numbers,
            [CONTROL["task_id"], CONTROL["batch_id"]],
        )
        historical_numbers = {
            str(_value(row, SOURCE_TO_WIDGET["数电发票号码"]))
            for row in existing
            if _value(row, SOURCE_TO_WIDGET["数电发票号码"])
            and not (
                str(_value(row, CONTROL["task_id"], "")) == task_id
                and str(_value(row, CONTROL["batch_id"], "")) == batch_id
            )
        }
        batch_numbers = _prior_batch_numbers(client, task_id, batch_id, attachment.order)
        classified, counters = classify_invoices(
            parsed.lines,
            buyer_names=buyer_names,
            supplier_names=supplier_names,
            historical_invoice_numbers=historical_numbers,
            batch_invoice_numbers=batch_numbers,
            duplicate_file=duplicate_file,
            missing_prefix=f"{batch_id}#{attachment.order:02d}",
            excluded_product_names=excluded_product_names,
            excluded_seller_names=excluded_seller_names,
            excluded_product_keywords=excluded_product_keywords,
            internal_company_names=internal_company_names,
        )
        orders = _line_orders(parsed.lines)
        existing_keys = {
            DETAIL_FORM_ID: _current_keys(client, DETAIL_FORM_ID, task_id, batch_id),
            FILTERED_FORM_ID: _current_keys(client, FILTERED_FORM_ID, task_id, batch_id),
            DUPLICATE_FORM_ID: _current_keys(client, DUPLICATE_FORM_ID, task_id, batch_id),
        }
        payloads: dict[str, list[dict[str, Any]]] = {
            DETAIL_FORM_ID: [],
            FILTERED_FORM_ID: [],
            DUPLICATE_FORM_ID: [],
        }
        abnormal = 0
        for invoice in classified:
            for line in invoice.lines:
                line_order = orders[line.excel_row]
                business_key = make_business_key(line, line_order, batch_id, attachment.order)
                if invoice.category == "filtered":
                    target = FILTERED_FORM_ID
                    payload = filtered_record(
                        line,
                        task_id=task_id,
                        batch_id=batch_id,
                        file_order=attachment.order,
                        filename=attachment.name,
                        invoice_line_order=line_order,
                        business_key=business_key,
                        reason=invoice.reason or "业务范围过滤",
                    )
                else:
                    cleaned = clean_line(line, line_order, batch_id, attachment.order)
                    if invoice.category == "new":
                        target = DETAIL_FORM_ID
                        payload = formal_record(
                            cleaned,
                            task_id=task_id,
                            batch_id=batch_id,
                            file_order=attachment.order,
                            filename=attachment.name,
                        )
                        abnormal += cleaned.clean_result == "异常"
                    else:
                        target = DUPLICATE_FORM_ID
                        payload = duplicate_record(
                            cleaned,
                            task_id=task_id,
                            batch_id=batch_id,
                            file_order=attachment.order,
                            filename=attachment.name,
                            reason=invoice.reason or "发票重复",
                        )
                if business_key not in existing_keys[target]:
                    payloads[target].append(payload)
                    existing_keys[target].add(business_key)

        for entry_id, rows in payloads.items():
            if rows:
                tx = uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"{batch_id}:{entry_id}:{attachment.order}",
                ).hex
                client.batch_create(
                    entry_id, rows, transaction_id_prefix=tx,
                    is_start_workflow=(entry_id == DETAIL_FORM_ID),
                )

        counters.line_abnormal = abnormal
        counters.validate()
        result.counters = counters
        # 文件级状态只由 SHA-256 是否重复决定；文件重复也是明细分流的最高优先级。
        result.status = "重复文件" if duplicate_file else "成功"
        result.summary = (
            f"处理完成：新增{counters.invoice_new}张/{counters.line_new}条，"
            f"过滤{counters.invoice_filtered}张/{counters.line_filtered}条，"
            f"重复{counters.invoice_duplicate}张/{counters.line_duplicate}条，"
            f"清洗异常{counters.line_abnormal}条。"
        )
        if not duplicate_file:
            batch_hashes.add(file_hash)
    except Exception as exc:
        LOGGER.exception("文件处理失败 file_order=%s filename=%s", attachment.order, attachment.name)
        result.status = "失败"
        result.summary = f"处理失败：{type(exc).__name__}: {str(exc)[:500]}"
    finally:
        result.completed_at = _now()
        session.close()
    return result


def _final_task_status(results: list[FileProcessResult]) -> str:
    failures = sum(result.status == "失败" for result in results)
    if failures == 0:
        return "全部成功"
    if failures == len(results):
        return "全部失败"
    return "部分失败"


def _process_task(settings: Settings, task_id: str, batch_id: str) -> dict[str, Any]:
    client = JiandaoyunClient(
        settings.jdy_api_key,
        APP_ID,
        connect_timeout=settings.connect_timeout_seconds,
        read_timeout=settings.read_timeout_seconds,
    )
    task = client.get_data(TASK_FORM_ID, task_id)
    current_batch = str(_value(task, TASK["batch_id"], "") or "")
    current_status = str(_value(task, TASK["status"], "") or "")
    if current_batch == batch_id and current_status in {"全部成功", "部分失败", "全部失败"}:
        return {"status": "already_completed", "task_id": task_id, "batch_id": batch_id}

    attachments = extract_attachments(task)
    results = _existing_results(task, attachments) if current_batch == batch_id else [_empty_result(a) for a in attachments]
    successful_hashes = {
        line.strip()
        for line in str(_value(task, TASK["successful_hashes"], "") or "").splitlines()
        if line.strip()
    }
    # 同一批次只读取一次基础名单：既能反映简道云最新数据，也保证批内口径一致。
    try:
        buyer_names = load_reference_names(
            client,
            entry_id=BUYER_COMPANY_FORM_ID,
            field=BUYER_COMPANY_NAME_FIELD,
            label="5.8供应链公司/公司名称",
        )
        supplier_names = load_reference_names(
            client,
            entry_id=SUPPLIER_ARCHIVE_FORM_ID,
            field=SUPPLIER_NAME_FIELD,
            label="5.6供应商档案/供应商名称",
        )
        excluded_product_names = settings.load_name_set("excluded_product_names.json")
        excluded_seller_names = settings.load_name_set("excluded_seller_names.json")
        excluded_product_keywords = settings.load_name_set("excluded_product_keywords.json")
        internal_company_names = load_reference_names(
            client,
            entry_id=INTERNAL_COMPANY_FORM_ID,
            field=INTERNAL_COMPANY_NAME_FIELD,
            label="4.7公司基础表/公司名称",
        )
        LOGGER.info("过滤名单读取完成 product_count=%s seller_count=%s keyword_count=%s internal_company_count=%s",
                    len(excluded_product_names), len(excluded_seller_names), len(excluded_product_keywords), len(internal_company_names))
        LOGGER.info(
            "基础名单读取完成 task_id=%s buyer_count=%s supplier_count=%s",
            task_id,
            len(buyer_names),
            len(supplier_names),
        )
    except Exception as exc:
        LOGGER.exception("基础名单读取失败 task_id=%s", task_id)
        completed_at = _now()
        message = f"基础名单读取失败：{type(exc).__name__}: {str(exc)[:500]}"
        for result in results:
            if result.status not in FINAL_FILE_STATUSES:
                result.status = "失败"
                result.summary = message
                result.started_at = result.started_at or completed_at
                result.completed_at = completed_at
        status = _final_task_status(results)
        client.update_data(
            TASK_FORM_ID,
            task_id,
            _task_update_payload(
                results,
                batch_id=batch_id,
                status=status,
                successful_hashes=successful_hashes,
                downstream_status="未触发",
                downstream_summary=message,
            ),
        )
        return {"status": status, "task_id": task_id, "batch_id": batch_id, "error": message}
    historical_hashes = _task_hashes(client, task_id)

    client.update_data(
        TASK_FORM_ID,
        task_id,
        _task_update_payload(
            results,
            batch_id=batch_id,
            status="处理中",
            successful_hashes=successful_hashes,
            downstream_status="未触发",
            downstream_summary="",
        ),
    )
    task = client.get_data(TASK_FORM_ID, task_id)
    results = _existing_results(task, attachments)

    for index, attachment in enumerate(attachments):
        if results[index].completed_at and results[index].status in FINAL_FILE_STATUSES:
            continue
        results[index] = process_file(
            client,
            settings,
            attachment,
            task_id=task_id,
            batch_id=batch_id,
            buyer_names=buyer_names,
            supplier_names=supplier_names,
            historical_hashes=historical_hashes,
            batch_hashes=successful_hashes,
            excluded_product_names=excluded_product_names,
            excluded_seller_names=excluded_seller_names,
            excluded_product_keywords=excluded_product_keywords,
            internal_company_names=internal_company_names,
        )
        client.update_data(
            TASK_FORM_ID,
            task_id,
            _task_update_payload(
                results,
                batch_id=batch_id,
                status="处理中",
                successful_hashes=successful_hashes,
                downstream_status="未触发",
                downstream_summary="",
            ),
        )

    status = _final_task_status(results)
    totals = FileCounters()
    for result in results:
        totals.add(result.counters)
    if totals.line_new == 0:
        downstream_status, downstream_summary = "无需触发", "本批次没有新增发票明细"
    elif not settings.downstream_url:
        downstream_status, downstream_summary = "无需触发", "尚未配置小A回调地址"
    else:
        client.update_data(
            TASK_FORM_ID,
            task_id,
            _task_update_payload(
                results,
                batch_id=batch_id,
                status="处理中",
                successful_hashes=successful_hashes,
                downstream_status="触发中",
                downstream_summary="正在通知小A",
            ),
        )
        downstream_status, downstream_summary = notify_downstream(
            settings.downstream_url,
            token=settings.downstream_token,
            batch_id=batch_id,
            timeout=(settings.connect_timeout_seconds, settings.read_timeout_seconds),
        )
    client.update_data(
        TASK_FORM_ID,
        task_id,
        _task_update_payload(
            results,
            batch_id=batch_id,
            status=status,
            successful_hashes=successful_hashes,
            downstream_status=downstream_status,
            downstream_summary=downstream_summary,
        ),
    )
    return {"status": status, "task_id": task_id, "batch_id": batch_id}


def process_task(settings: Settings, task_id: str, batch_id: str) -> dict[str, Any]:
    """Run one batch and always release its ephemeral files, including fatal paths."""
    try:
        return _process_task(settings, task_id, batch_id)
    finally:
        clear_temp_dir(Path("/tmp/invoice-cleaner") / batch_id)
