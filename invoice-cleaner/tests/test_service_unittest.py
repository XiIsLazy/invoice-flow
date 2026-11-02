from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from invoice_cleaner.fields import CLEAN, CONTROL, DETAIL_FORM_ID, DUPLICATE_FORM_ID, EXPECTED_HEADERS, FILTERED_FORM_ID, FILE_RESULT, FILTER_REASON_FIELD, TASK
from invoice_cleaner.models import Attachment
from invoice_cleaner.service import _task_update_payload, process_file
from invoice_cleaner.settings import Settings


class FakeClient:
    def __init__(self) -> None:
        self.created: dict[str, list[dict[str, object]]] = {}
        self.workflow_calls: list[tuple[str, bool]] = []

    def list_data(self, entry_id: str, **kwargs: object) -> list[dict[str, object]]:
        return []

    def batch_create(
        self,
        entry_id: str,
        data_list: list[dict[str, object]],
        *,
        transaction_id_prefix: str,
        is_start_workflow: bool = False,
    ) -> list[str]:
        self.created.setdefault(entry_id, []).extend(data_list)
        self.workflow_calls.append((entry_id, is_start_workflow))
        return [f"id-{index}" for index in range(len(data_list))]


def source_row(invoice_number: str, buyer: str) -> list[object]:
    values: dict[str, object] = {header: f"value-{header}" for header in EXPECTED_HEADERS}
    values.update(
        {
            "序号": invoice_number,
            "数电发票号码": invoice_number,
            "销方识别号": "seller-code",
            "销方名称": "有效供应商",
            "购方识别号": "buyer-code",
            "购买方名称": buyer,
            "开票日期": datetime(2026, 6, 22, 12, 0),
            "税收分类编码": "109",
            "货物或应税劳务名称": "*发动机*调速器",
            "规格型号": "A1",
            "单位": "件",
            "数量": 2,
            "单价": 10,
            "金额": 20,
            "税率": "13%",
            "税额": 2.6,
            "价税合计": 22.6,
            "发票来源": "电子发票服务平台",
            "发票票种": "数电发票（增值税专用发票）",
            "发票状态": "正常",
            "是否正数发票": "是",
            "发票风险等级": "正常",
            "开票人": "张三",
            "备注": "OZ199-070250908-CG-1",
        }
    )
    return [values[header] for header in EXPECTED_HEADERS]


class ServiceFileTests(unittest.TestCase):
    def test_batch_reads_internal_companies_and_writes_all_reasons_with_newlines(self) -> None:
        from invoice_cleaner.fields import (
            BUYER_COMPANY_FORM_ID, BUYER_COMPANY_NAME_FIELD, INTERNAL_COMPANY_FORM_ID,
            INTERNAL_COMPANY_NAME_FIELD, SUPPLIER_ARCHIVE_FORM_ID, SUPPLIER_NAME_FIELD,
        )
        from invoice_cleaner.service import process_task

        class TaskClient(FakeClient):
            def __init__(self):
                super().__init__()
                self.calls = []
                self.task = {TASK["attachments_1_10"]: [{"id":"one","name":"one.xlsx","url":"https://files.jiandaoyun.com/x"}]}

            def get_data(self, entry_id, data_id):
                return self.task

            def update_data(self, entry_id, data_id, data):
                self.task.update(data)

            def list_data(self, entry_id, **kwargs):
                self.calls.append((entry_id, kwargs))
                if entry_id == BUYER_COMPANY_FORM_ID:
                    return [{BUYER_COMPANY_NAME_FIELD: "有效购买方"}]
                if entry_id == SUPPLIER_ARCHIVE_FORM_ID:
                    return [{SUPPLIER_NAME_FIELD: "有效供应商"}]
                if entry_id == INTERNAL_COMPANY_FORM_ID:
                    return [{INTERNAL_COMPANY_NAME_FIELD: "有效供应商"}]
                return []

        config = Path(__file__).parents[1] / "config"
        settings = Settings("api", "hook", "internal", "https://self", None, None, config)
        client = TaskClient()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "one.xlsx"
            book = Workbook()
            book.active.append(list(EXPECTED_HEADERS))
            first = source_row("INV-A", "有效购买方")
            first[list(EXPECTED_HEADERS).index("货物或应税劳务名称")] = "*经纪代理服务*代理报关费"
            book.active.append(first)
            book.active.append(source_row("INV-A", "有效购买方"))
            book.save(path)
            with patch("invoice_cleaner.service.JiandaoyunClient", return_value=client), \
                 patch("invoice_cleaner.service.download_attachment", return_value=(path, "hash")):
                result = process_task(settings,"task-test","batch-test")
        self.assertEqual(result["status"], "全部成功")
        self.assertEqual(sum(entry == INTERNAL_COMPANY_FORM_ID for entry,_ in client.calls), 1)
        self.assertNotIn(DETAIL_FORM_ID, client.created)
        records = client.created[FILTERED_FORM_ID]
        self.assertEqual(len(records),2)
        reason = records[0][FILTER_REASON_FIELD]["value"]
        self.assertIn("4.7公司基础表",reason)
        self.assertTrue(all("模糊关键词："+k in reason for k in ["代理","报关","费"]))
        self.assertGreaterEqual(len(reason.splitlines()),4)
        self.assertNotIn("模糊关键词",records[1][FILTER_REASON_FIELD]["value"])
        self.assertEqual(client.task[TASK["invoice_filtered"]]["value"],1)
        self.assertEqual(client.task[TASK["line_filtered"]]["value"],2)
        self.assertEqual(client.task[TASK["downstream_status"]]["value"],"无需触发")

    def test_mixed_invoice_preserves_original_line_order_and_routes_each_line_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.xlsx"
            workbook = Workbook()
            workbook.active.title = "发票明细导出"
            workbook.active.append(list(EXPECTED_HEADERS))
            first = source_row("INV-A", "有效购买方")
            first[list(EXPECTED_HEADERS).index("货物或应税劳务名称")] = "*服务*运费"
            workbook.active.append(first)
            workbook.active.append(source_row("INV-A", "有效购买方"))
            workbook.save(path)
            settings = Settings("api", "hook", "internal", "https://self", None, None, Path(directory))
            attachment = Attachment(1, "发票（1-10）", "file-1", "mixed.xlsx", "https://files.jiandaoyun.com/x")
            client = FakeClient()
            with patch("invoice_cleaner.service.download_attachment", return_value=(path, "hash-1")):
                result = process_file(client, settings, attachment, task_id="task-1", batch_id="batch-1",
                                      buyer_names=frozenset({"有效购买方"}), supplier_names=frozenset({"有效供应商"}),
                                      historical_hashes=set(), batch_hashes=set(), excluded_product_names=frozenset({"运费"}))
        self.assertEqual(result.status, "成功")
        self.assertEqual((result.counters.invoice_new, result.counters.invoice_filtered), (1, 0))
        self.assertEqual((result.counters.line_new, result.counters.line_filtered), (1, 1))
        formal, filtered = client.created[DETAIL_FORM_ID], client.created[FILTERED_FORM_ID]
        self.assertEqual(len(formal), 1)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(formal[0][CONTROL["invoice_line_order"]]["value"], 2)
        self.assertEqual(filtered[0][CONTROL["invoice_line_order"]]["value"], 1)
        self.assertEqual(filtered[0][CLEAN["chinese_name"]]["value"], "运费")
        self.assertIn((DETAIL_FORM_ID, True), client.workflow_calls)
        self.assertIn((FILTERED_FORM_ID, False), client.workflow_calls)

    def test_invalid_file_can_write_failure_summary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.xlsx"
            workbook = Workbook()
            workbook.active.append(["不是发票明细表"])
            workbook.save(path)
            settings = Settings("api", "hook", "internal", "https://self", None, None, Path(directory))
            attachment = Attachment(1, "发票（1-10）", "file-1", "invalid.xlsx", "https://files.jiandaoyun.com/x")
            with patch("invoice_cleaner.service.download_attachment", return_value=(path, "hash-1")):
                result = process_file(
                    FakeClient(), settings, attachment, task_id="task-1", batch_id="batch-1",
                    buyer_names=frozenset({"有效购买方"}), supplier_names=frozenset({"有效供应商"}),
                    historical_hashes=set(), batch_hashes=set(),
                )
            payload = _task_update_payload(
                [result], batch_id="batch-1", status="全部失败", successful_hashes=set(),
                downstream_status="未触发", downstream_summary="",
            )
        self.assertEqual(result.status, "失败")
        self.assertTrue(result.started_at)
        self.assertTrue(result.completed_at)
        self.assertEqual(payload[TASK["file_failed"]]["value"], 1)
        self.assertIn("失败1个", payload[TASK["summary"]]["value"])
        self.assertIn("未找到符合发票明细结构", result.summary)

    def test_one_file_can_write_formal_and_filtered_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "信息汇总表"
            sheet.append(list(EXPECTED_HEADERS))
            sheet.append(source_row("INV-1", "有效购买方"))
            sheet.append(source_row("INV-2", "范围外购买方"))
            workbook.save(path)

            settings = Settings("api", "hook", "internal", "https://self", None, None, Path(directory))
            attachment = Attachment(1, "发票（1-10）", "file-1", "sample.xlsx", "https://files.jiandaoyun.com/x")
            client = FakeClient()
            with patch("invoice_cleaner.service.download_attachment", return_value=(path, "hash-1")):
                result = process_file(
                    client,  # type: ignore[arg-type]
                    settings,
                    attachment,
                    task_id="task-1",
                    batch_id="batch-1",
                    buyer_names=frozenset({"有效购买方"}),
                    supplier_names=frozenset({"有效供应商"}),
                    historical_hashes=set(),
                    batch_hashes=set(),
                )

        self.assertEqual(result.status, "成功")
        self.assertEqual((result.counters.invoice_total, result.counters.invoice_new, result.counters.invoice_filtered), (2, 1, 1))
        self.assertEqual(len(client.created[DETAIL_FORM_ID]), 1)
        self.assertEqual(len(client.created[FILTERED_FORM_ID]), 1)

    def test_duplicate_file_routes_all_invoices_to_duplicate_form(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "filtered-duplicate.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "信息汇总表"
            sheet.append(list(EXPECTED_HEADERS))
            sheet.append(source_row("INV-1", "范围外购买方"))
            workbook.save(path)

            settings = Settings("api", "hook", "internal", "https://self", None, None, Path(directory))
            attachment = Attachment(
                1,
                "发票（1-10）",
                "file-1",
                "filtered-duplicate.xlsx",
                "https://files.jiandaoyun.com/x",
            )
            client = FakeClient()
            with patch("invoice_cleaner.service.download_attachment", return_value=(path, "existing-hash")):
                result = process_file(
                    client,  # type: ignore[arg-type]
                    settings,
                    attachment,
                    task_id="task-1",
                    batch_id="batch-1",
                    buyer_names=frozenset({"有效购买方"}),
                    supplier_names=frozenset({"有效供应商"}),
                    historical_hashes={"existing-hash"},
                    batch_hashes=set(),
                )

        self.assertEqual(result.status, "重复文件")
        self.assertEqual(result.counters.invoice_filtered, 0)
        self.assertEqual(result.counters.invoice_duplicate, 1)
        self.assertEqual(len(client.created[DUPLICATE_FORM_ID]), 1)
        self.assertNotIn(FILTERED_FORM_ID, client.created)
        self.assertEqual(client.workflow_calls, [(DUPLICATE_FORM_ID, False)])


if __name__ == "__main__":
    unittest.main()
