from __future__ import annotations

from collections import OrderedDict

from .models import ClassifiedInvoice, FileCounters, ParsedLine
from .cleaner import extract_chinese_name

DUPLICATE_FILE = "文件内容重复：相同SHA-256文件已成功处理"
DUPLICATE_HISTORY = "历史发票重复：数电发票号码已存在于发票明细"
DUPLICATE_BATCH = "本批次发票重复：数电发票号码已在前序附件中导入"
FILTER_BUYER = "购买方名称不在开票公司范围"
FILTER_SELLER = "销方名称不在供应商白名单"


def group_invoices(lines: list[ParsedLine], missing_prefix: str) -> list[tuple[str, list[ParsedLine]]]:
    groups: OrderedDict[str, list[ParsedLine]] = OrderedDict()
    for line in lines:
        key = line.invoice_number or f"{missing_prefix}#ROW#{line.excel_row}"
        groups.setdefault(key, []).append(line)
    return list(groups.items())


def classify_invoices(
    lines: list[ParsedLine],
    *,
    buyer_names: frozenset[str],
    supplier_names: frozenset[str],
    historical_invoice_numbers: set[str],
    batch_invoice_numbers: set[str],
    duplicate_file: bool,
    missing_prefix: str,
    excluded_product_names: frozenset[str] = frozenset(),
    excluded_seller_names: frozenset[str] = frozenset(),
    excluded_product_keywords: frozenset[str] = frozenset(),
    internal_company_names: frozenset[str] = frozenset(),
) -> tuple[list[ClassifiedInvoice], FileCounters]:
    classified: list[ClassifiedInvoice] = []
    counters = FileCounters(line_total=len(lines))
    groups = group_invoices(lines, missing_prefix)
    counters.invoice_total = len(groups)

    for group_key, invoice_lines in groups:
        invoice_number = invoice_lines[0].invoice_number
        if duplicate_file:
            category = ClassifiedInvoice("duplicate", invoice_lines, DUPLICATE_FILE, "file")
        else:
            # Collect every applicable invoice-level reason instead of stopping
            # after the first rule. Product rules add reasons for each line.
            invoice_reasons: list[str] = []
            if any(line.buyer_name not in buyer_names for line in invoice_lines):
                invoice_reasons.append(FILTER_BUYER)
            if any(line.seller_name not in supplier_names for line in invoice_lines):
                invoice_reasons.append(FILTER_SELLER)
            special_names = sorted({line.seller_name for line in invoice_lines if line.seller_name in excluded_seller_names})
            if special_names:
                invoice_reasons.append("销方名称在特例过滤名单中：" + "、".join(special_names))
            internal_names = sorted({line.seller_name for line in invoice_lines if line.seller_name in internal_company_names})
            if internal_names:
                invoice_reasons.append("内部发票：销方名称在4.7公司基础表中：" + "、".join(internal_names))
            remaining: list[ParsedLine] = []
            for line in invoice_lines:
                reasons = list(invoice_reasons)
                name = extract_chinese_name(line.values.get("货物或应税劳务名称"))
                if name and name in excluded_product_names:
                    reasons.append("商品中文名在过滤名单中：" + name)
                # Match the full source field, including the category and any
                # internal specification stars, as used in the approved audit.
                original = str(line.values.get("货物或应税劳务名称") or "")
                for keyword in sorted(excluded_product_keywords):
                    if keyword in original:
                        reasons.append("货物或应税劳务名称命中模糊关键词：" + keyword)
                if reasons:
                    classified.append(ClassifiedInvoice("filtered", [line], "\n".join(dict.fromkeys(reasons))))
                    counters.line_filtered += 1
                else:
                    remaining.append(line)
            if not remaining:
                counters.invoice_filtered += 1
                continue
            # Mixed invoices count once as new/duplicate; only fully filtered
            # invoices contribute to invoice_filtered. Each line has one route.
            if invoice_number and invoice_number in batch_invoice_numbers:
                category = ClassifiedInvoice("duplicate", remaining, DUPLICATE_BATCH, "batch")
            elif invoice_number and invoice_number in historical_invoice_numbers:
                category = ClassifiedInvoice("duplicate", remaining, DUPLICATE_HISTORY, "history")
            else:
                category = ClassifiedInvoice("new", remaining)
                if invoice_number:
                    batch_invoice_numbers.add(invoice_number)
        classified.append(category)

        count = len(category.lines)
        if category.category == "new":
            counters.invoice_new += 1
            counters.line_new += count
        elif category.category == "filtered":
            counters.invoice_filtered += 1
            counters.line_filtered += count
        else:
            counters.invoice_duplicate += 1
            counters.line_duplicate += count

    counters.validate()
    return classified, counters
