from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from invoice_cleaner.excel_parser import WorkbookFormatError, parse_workbook
from invoice_cleaner.fields import EXPECTED_HEADERS


def write_workbook(path: Path, headers: list[str], rows: list[list[object]], title: str = "信息汇总表") -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    workbook.save(path)


def base_row() -> list[object]:
    values = {header: f"value-{header}" for header in EXPECTED_HEADERS}
    values.update(
        {
            "序号": "1",
            "数电发票号码": "123",
            "购买方名称": "重庆品皓智科技有限公司",
            "开票日期": "2026-06-22 15:58:43",
            "数量": 2,
            "单价": 10,
            "金额": 20,
            "税额": 2.6,
            "价税合计": 22.6,
        }
    )
    return [values[header] for header in EXPECTED_HEADERS]


def test_parse_original_27_columns(tmp_path: Path) -> None:
    path = tmp_path / "source.xlsx"
    write_workbook(path, list(EXPECTED_HEADERS), [base_row()])
    parsed = parse_workbook(path)
    assert parsed.buyer_name == "重庆品皓智科技有限公司"
    assert parsed.lines[0].excel_row == 2
    assert str(parsed.lines[0].values["单价"]) == "10"


def test_accepts_demo_unit_price_columns_and_ignores_tax_inclusive_formula(tmp_path: Path) -> None:
    headers = list(EXPECTED_HEADERS)
    unit_price_index = headers.index("单价")
    headers[unit_price_index] = "单价（不含税）"
    headers.insert(unit_price_index + 1, "单价（含税）")
    row = base_row()
    row.insert(unit_price_index + 1, "=P2*S2")
    path = tmp_path / "demo.xlsx"
    write_workbook(path, headers, [row])
    parsed = parse_workbook(path)
    assert str(parsed.lines[0].values["单价"]) == "10"


def test_accepts_renamed_detail_sheet(tmp_path: Path) -> None:
    path = tmp_path / "bad.xlsx"
    write_workbook(path, list(EXPECTED_HEADERS), [base_row()], title="其他")
    assert len(parse_workbook(path).lines) == 1


def test_finds_headers_after_title_and_ignores_unrelated_sheet(tmp_path: Path) -> None:
    path = tmp_path / "title.xlsx"
    workbook = Workbook()
    workbook.active.title = "说明"
    workbook.active.append(["查询结果说明"])
    sheet = workbook.create_sheet("近一年进项发票")
    sheet.append(["导出时间：2026-10-12"])
    sheet.append([])
    sheet.append(list(EXPECTED_HEADERS))
    sheet.append(base_row())
    workbook.save(path)
    parsed = parse_workbook(path)
    assert parsed.lines[0].excel_row == 4


def test_rejects_ambiguous_detail_sheets(tmp_path: Path) -> None:
    path = tmp_path / "ambiguous.xlsx"
    workbook = Workbook()
    workbook.active.title = "明细A"
    for sheet in [workbook.active, workbook.create_sheet("明细B")]:
        sheet.append(list(EXPECTED_HEADERS))
        sheet.append(base_row())
    workbook.save(path)
    with pytest.raises(WorkbookFormatError, match="多个工作表"):
        parse_workbook(path)


def test_prefers_valid_summary_sheet(tmp_path: Path) -> None:
    path = tmp_path / "preferred.xlsx"
    workbook = Workbook()
    workbook.active.title = "信息汇总表"
    workbook.active.append(list(EXPECTED_HEADERS))
    workbook.active.append(base_row())
    other = workbook.create_sheet("其他明细")
    other.append(list(EXPECTED_HEADERS))
    other.append(base_row())
    other.append(base_row())
    workbook.save(path)
    assert len(parse_workbook(path).lines) == 1


def test_rejects_missing_required_header(tmp_path: Path) -> None:
    path = tmp_path / "missing.xlsx"
    write_workbook(path, list(EXPECTED_HEADERS)[:-1], [base_row()[:-1]], title="其他")
    with pytest.raises(WorkbookFormatError, match="缺少表头：备注"):
        parse_workbook(path)


def test_rejects_duplicate_required_header(tmp_path: Path) -> None:
    path = tmp_path / "duplicates.xlsx"
    write_workbook(path, list(EXPECTED_HEADERS) + ["单位"], [base_row() + ["件"]])
    with pytest.raises(WorkbookFormatError, match="表头重复：单位"):
        parse_workbook(path)


def test_accepts_multiple_buyers_for_later_per_invoice_filtering(tmp_path: Path) -> None:
    first = base_row()
    second = base_row()
    second[list(EXPECTED_HEADERS).index("购买方名称")] = "另一家公司"
    path = tmp_path / "buyers.xlsx"
    write_workbook(path, list(EXPECTED_HEADERS), [first, second])
    parsed = parse_workbook(path)
    assert parsed.buyer_names == ("另一家公司", "重庆品皓智科技有限公司")
