from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .contracts import extract_contracts
from .models import CleanedLine, ParsedLine

REQUIRED_FIELDS = (
    "数电发票号码",
    "销方识别号",
    "销方名称",
    "购方识别号",
    "购买方名称",
    "开票日期",
    "税收分类编码",
    "货物或应税劳务名称",
    "规格型号",
    "单位",
    "数量",
    "单价",
    "金额",
    "税率",
    "税额",
    "价税合计",
    "发票来源",
    "发票票种",
    "发票状态",
    "是否正数发票",
    "发票风险等级",
    "开票人",
)


def extract_chinese_name(value: object) -> str | None:
    text = str(value or "").replace("＊", "*")
    parts = [part.strip() for part in text.split("*") if part.strip()]
    return parts[-1] if parts else None


def _is_missing(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _inclusive_unit_price(total: object, quantity: object) -> Decimal | None:
    if total is None or quantity is None:
        return None
    try:
        total_decimal = total if isinstance(total, Decimal) else Decimal(str(total))
        quantity_decimal = quantity if isinstance(quantity, Decimal) else Decimal(str(quantity))
        if quantity_decimal == 0:
            return None
        return (total_decimal / quantity_decimal).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError, ZeroDivisionError):
        return None


def make_business_key(
    line: ParsedLine,
    invoice_line_order: int,
    batch_id: str,
    file_order: int,
) -> str:
    if line.invoice_number:
        return f"{line.invoice_number}#{invoice_line_order:03d}"
    return f"{batch_id}#{file_order:02d}#{line.excel_row}"


def clean_line(line: ParsedLine, invoice_line_order: int, batch_id: str, file_order: int) -> CleanedLine:
    alerts: list[str] = []
    values = line.values
    chinese_name = extract_chinese_name(values.get("货物或应税劳务名称"))

    for field in REQUIRED_FIELDS:
        if field in line.invalid_fields or _is_missing(values.get(field)):
            alerts.append(f"{field}缺失或无法解析")
    if not chinese_name:
        alerts.append("清洗后中文名缺失")

    contracts = extract_contracts(values.get("备注"))
    negative = str(values.get("是否正数发票") or "").strip() == "否"
    if negative:
        remark_check = "正常"
    elif contracts.sales or contracts.purchases:
        remark_check = "正常"
    elif contracts.has_contract_like_text:
        remark_check = "格式异常"
        alerts.append("备注中的合同号格式异常")
    else:
        remark_check = "缺失"
        alerts.append("备注中未识别到销售合同号或采购合同号")

    inclusive_price = _inclusive_unit_price(values.get("价税合计"), values.get("数量"))
    if inclusive_price is None:
        alerts.append("含税单价计算异常")

    information: list[str] = []
    if len(contracts.sales) > 1:
        information.append("存在多个销售合同号")
    if len(contracts.purchases) > 1:
        information.append("存在多个采购合同号")

    return CleanedLine(
        parsed=line,
        invoice_line_order=invoice_line_order,
        business_key=make_business_key(line, invoice_line_order, batch_id, file_order),
        chinese_name=chinese_name,
        tax_inclusive_unit_price=inclusive_price,
        sales_contracts=contracts.sales,
        purchase_contracts=contracts.purchases,
        remark_check=remark_check,
        clean_result="异常" if alerts else "正常",
        alerts=alerts,
        information=information,
    )


def numbered(items: list[str]) -> str:
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, start=1))
