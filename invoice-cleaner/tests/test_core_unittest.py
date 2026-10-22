from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from invoice_cleaner.classifier import DUPLICATE_FILE, classify_invoices
from invoice_cleaner.cleaner import clean_line, extract_chinese_name
from invoice_cleaner.excel_parser import parse_workbook
from invoice_cleaner.fields import EXPECTED_HEADERS
from invoice_cleaner.handler import handler, verify_jdy_signature
from invoice_cleaner.models import ParsedLine
from invoice_cleaner.settings import Settings


class CoreTests(unittest.TestCase):
    def valid_line(self, **overrides: object) -> ParsedLine:
        values = {
            "数电发票号码": "26502000001335784816",
            "销方识别号": "SELLER",
            "销方名称": "供应商",
            "购方识别号": "BUYER",
            "购买方名称": "重庆品皓智科技有限公司",
            "开票日期": datetime(2026, 6, 22, 12, 0),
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

    def test_cleaning(self) -> None:
        self.assertEqual(extract_chinese_name("*运输*公路*运费"), "运费")
        cleaned = clean_line(self.valid_line(), 1, "batch", 1)
        self.assertEqual(cleaned.tax_inclusive_unit_price, Decimal("11.30"))
        self.assertEqual(cleaned.sales_contracts, ["OZ199-070250908"])
        self.assertEqual(cleaned.purchase_contracts, ["OZ199-070250908-CG-1"])
        self.assertEqual(cleaned.clean_result, "正常")

    def test_negative_remark_is_normal(self) -> None:
        cleaned = clean_line(
            self.valid_line(
                **{
                    "是否正数发票": "否",
                    "数量": Decimal("-9"),
                    "价税合计": Decimal("-101.7"),
                    "备注": "被红冲蓝字数电发票号码：26502000001335784816 红字发票信息确认单编号：50090626081000804469",
                }
            ),
            1,
            "batch",
            1,
        )
        self.assertEqual(cleaned.remark_check, "正常")
        self.assertFalse(any("合同号" in item for item in cleaned.alerts))

    def test_file_duplicate_precedes_filter(self) -> None:
        lines = [
            ParsedLine(2, {"数电发票号码": "A", "销方名称": "未知", "购买方名称": "购买方"}),
            ParsedLine(3, {"数电发票号码": "B", "销方名称": "供应商", "购买方名称": "购买方"}),
        ]
        classified, counters = classify_invoices(
            lines,
            buyer_names=frozenset({"购买方"}),
            supplier_names=frozenset({"供应商"}),
            historical_invoice_numbers={"A", "B"},
            batch_invoice_numbers=set(),
            duplicate_file=True,
            missing_prefix="batch#01",
        )
        self.assertEqual(classified[0].reason, DUPLICATE_FILE)
        self.assertEqual(classified[1].reason, DUPLICATE_FILE)
        self.assertEqual(counters.invoice_total, counters.invoice_filtered + counters.invoice_duplicate)

    def test_excel_parser_original_headers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "信息汇总表"
            sheet.append(list(EXPECTED_HEADERS))
            row = {header: f"value-{header}" for header in EXPECTED_HEADERS}
            row.update(
                {
                    "数电发票号码": "123",
                    "购买方名称": "重庆品皓智科技有限公司",
                    "开票日期": "2026-06-22 15:58:43",
                    "数量": 1,
                    "单价": 10,
                    "金额": 10,
                    "税额": 1.3,
                    "价税合计": 11.3,
                }
            )
            sheet.append([row[header] for header in EXPECTED_HEADERS])
            workbook.save(path)
            parsed = parse_workbook(path)
            self.assertEqual(parsed.buyer_names, ("重庆品皓智科技有限公司",))
            self.assertEqual(parsed.lines[0].excel_row, 2)

    def test_webhook_signature_and_start(self) -> None:
        body = json.dumps({"op": "data_create", "data": {"_id": "task-1"}}, ensure_ascii=False)
        nonce, timestamp, secret = "abc", "123", "hook-secret"
        signature = hashlib.sha1(f"{nonce}:{body}:{secret}:{timestamp}".encode()).hexdigest()
        event = {
            "body": body,
            "isBase64Encoded": False,
            "headers": {"X-JDY-Signature": signature},
            "queryParameters": {"nonce": nonce, "timestamp": timestamp},
            "requestContext": {"http": {"method": "POST"}},
        }
        self.assertTrue(verify_jdy_signature(event, secret))
        env = {
            "JDY_API_KEY": "api",
            "JDY_WEBHOOK_SECRET": secret,
            "INVOICE_CLEANER_INTERNAL_TOKEN": "internal",
            "INVOICE_CLEANER_SELF_URL": "https://example.fcapp.run",
        }
        with patch.dict(os.environ, env, clear=True), patch("invoice_cleaner.handler._submit_worker") as submit:
            response = handler(json.dumps(event).encode(), object())
        self.assertEqual(response["statusCode"], 200)
        submit.assert_called_once()

    def test_supplier_whitelist_count(self) -> None:
        config = Path(__file__).resolve().parents[1] / "config"
        settings = Settings("a", "b", "c", "https://x", None, None, config)
        self.assertEqual(len(settings.load_name_set("supplier_names.json")), 1814)


if __name__ == "__main__":
    unittest.main()
