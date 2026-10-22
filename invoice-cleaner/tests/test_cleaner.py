from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from invoice_cleaner.cleaner import clean_line, extract_chinese_name, make_business_key, numbered
from invoice_cleaner.models import ParsedLine


def valid_line(**overrides: object) -> ParsedLine:
    values = {
        "数电发票号码": "26502000001335784816",
        "销方识别号": "SELLER",
        "销方名称": "供应商",
        "购方识别号": "BUYER",
        "购买方名称": "重庆品皓智科技有限公司",
        "开票日期": datetime(2026, 6, 22, 12, 0, 0),
        "税收分类编码": "109",
        "货物或应税劳务名称": "*发动机*调速控制器",
        "规格型号": "A1",
        "单位": "件",
        "数量": Decimal("2"),
        "单价": Decimal("10"),
        "金额": Decimal("20"),
        "税率": "13%",
        "税额": Decimal("2.6"),
        "价税合计": Decimal("22.6"),
        "发票来源": "电子发票服务平台",
        "发票票种": "数电发票（增值税专用发票）",
        "发票状态": "正常",
        "是否正数发票": "是",
        "发票风险等级": "正常",
        "开票人": "张三",
        "备注": "OZ199-070250908-CG-1",
    }
    values.update(overrides)
    return ParsedLine(2, values)


def test_chinese_name_uses_last_star_segment() -> None:
    assert extract_chinese_name("*交通运输服务*运输服务*运输费") == "运输费"
    assert extract_chinese_name("＊＊发动机＊发动机总成") == "发动机总成"


def test_clean_line_extracts_contracts_and_tax_inclusive_price() -> None:
    cleaned = clean_line(valid_line(), 1, "batch", 1)
    assert cleaned.chinese_name == "调速控制器"
    assert cleaned.tax_inclusive_unit_price == Decimal("11.30")
    assert cleaned.sales_contracts == ["OZ199-070250908"]
    assert cleaned.purchase_contracts == ["OZ199-070250908-CG-1"]
    assert cleaned.clean_result == "正常"


def test_negative_invoice_remark_is_normal() -> None:
    line = valid_line(
        **{
            "是否正数发票": "否",
            "数量": Decimal("-9"),
            "价税合计": Decimal("-101.7"),
            "备注": "被红冲蓝字数电发票号码：26502000001335784816 红字发票信息确认单编号：50090626081000804469",
        }
    )
    cleaned = clean_line(line, 1, "batch", 1)
    assert cleaned.remark_check == "正常"
    assert not any("合同号" in alert for alert in cleaned.alerts)
    assert cleaned.tax_inclusive_unit_price == Decimal("11.30")


def test_zero_is_not_missing_but_unit_price_cannot_be_computed() -> None:
    cleaned = clean_line(valid_line(**{"数量": Decimal("0"), "税额": Decimal("0")}), 1, "batch", 1)
    assert not any(alert.startswith("数量缺失") for alert in cleaned.alerts)
    assert "含税单价计算异常" in cleaned.alerts


def test_missing_invoice_number_uses_fallback_key() -> None:
    line = valid_line(**{"数电发票号码": None})
    assert make_business_key(line, 1, "batch-id", 3) == "batch-id#03#2"
    cleaned = clean_line(line, 1, "batch-id", 3)
    assert cleaned.clean_result == "异常"
    assert any("数电发票号码" in alert for alert in cleaned.alerts)


def test_numbered_alerts_restart_at_one() -> None:
    assert numbered(["单位缺失", "合同号缺失"]) == "1. 单位缺失\n2. 合同号缺失"
