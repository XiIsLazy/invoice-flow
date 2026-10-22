from __future__ import annotations

APP_ID = "63849bc44889d7000a43ece7"
TASK_FORM_ID = "6a98da99c222544e04b59630"
DETAIL_FORM_ID = "6a991532681ad2e3dc624e14"
FILTERED_FORM_ID = "6a9a729ba2a85476bacd2be7"
DUPLICATE_FORM_ID = "6a9a771c004b95e3df1bfef0"

# 每个导入批次开始时，从这三张基础表读取一次最新名单。
BUYER_COMPANY_FORM_ID = "68ec9ebb05ebe89d3020220b"  # 5.8供应链公司
BUYER_COMPANY_NAME_FIELD = "_widget_1760337596127"  # 公司名称
SUPPLIER_ARCHIVE_FORM_ID = "639e99f89c4847000aacc241"  # 5.6供应商档案
SUPPLIER_NAME_FIELD = "_widget_1670478686689"  # 供应商名称
INTERNAL_COMPANY_FORM_ID = "63d1d66877808d0008523a2a"  # 4.7公司基础表
INTERNAL_COMPANY_NAME_FIELD = "_widget_1674696297167"  # 公司名称

TASK = {
    "attachments_1_10": "_widget_1788402329715",
    "attachments_11_20": "_widget_1788402329716",
    "status": "_widget_1788402329723",
    "batch_id": "_widget_1788402329725",
    "successful_hashes": "_widget_1788402329726",
    "file_total": "_widget_1788402329730",
    "file_success": "_widget_1788402329731",
    "file_duplicate": "_widget_1788507052792",
    "file_failed": "_widget_1788402329732",
    "invoice_total": "_widget_1788402329733",
    "invoice_new": "_widget_1788402329734",
    "invoice_filtered": "_widget_1788507052780",
    "invoice_duplicate": "_widget_1788402329735",
    "line_total": "_widget_1788402329736",
    "line_new": "_widget_1788402329737",
    "line_filtered": "_widget_1788507052781",
    "line_duplicate": "_widget_1788402329738",
    "line_abnormal": "_widget_1788402329739",
    "summary": "_widget_1788402329740",
    "downstream_status": "_widget_1788402329741",
    "downstream_summary": "_widget_1788402329744",
    "file_results": "_widget_1788402329756",
}

FILE_RESULT = {
    "order": "_widget_1788402329758",
    "attachment_group": "_widget_1788402329759",
    "file_id": "_widget_1788402329760",
    "filename": "_widget_1788402329761",
    "sha256": "_widget_1788402329762",
    "buyer_name": "_widget_1788402329763",
    "status": "_widget_1788402329764",
    "invoice_total": "_widget_1788402329766",
    "invoice_new": "_widget_1788402329767",
    "invoice_filtered": "_widget_1788507052786",
    "invoice_duplicate": "_widget_1788402329768",
    "line_total": "_widget_1788402329769",
    "line_new": "_widget_1788402329770",
    "line_filtered": "_widget_1788507052787",
    "line_duplicate": "_widget_1788402329772",
    "line_abnormal": "_widget_1788402329773",
    "summary": "_widget_1788402329775",
    "started_at": "_widget_1788402329776",
    "completed_at": "_widget_1788402329777",
}

CONTROL = {
    "task_id": "_widget_1788417330886",
    "batch_id": "_widget_1788417330887",
    "file_order": "_widget_1788417330889",
    "filename": "_widget_1788417330890",
    "excel_row": "_widget_1788417330892",
    "invoice_line_order": "_widget_1788417330893",
    "business_key": "_widget_1788505944884",
    "clean_result": "_widget_1788417330894",
    "clean_alert": "_widget_1788417330896",
    "info": "_widget_1788417330897",
    "match_status": "_widget_1788417330898",
}

SOURCE_TO_WIDGET = {
    "序号": "_widget_1788417330901",
    "发票代码": "_widget_1788417330900",
    "发票号码": "_widget_1788417330902",
    "数电发票号码": "_widget_1788417330903",
    "销方识别号": "_widget_1788417330904",
    "销方名称": "_widget_1788417330905",
    "购方识别号": "_widget_1788417330906",
    "购买方名称": "_widget_1788417330907",
    "开票日期": "_widget_1788417330910",
    "税收分类编码": "_widget_1788417330909",
    "特定业务类型": "_widget_1788417330911",
    "货物或应税劳务名称": "_widget_1788417330912",
    "规格型号": "_widget_1788417330913",
    "单位": "_widget_1788417330914",
    "数量": "_widget_1788417330915",
    "单价": "_widget_1788417330916",
    "金额": "_widget_1788417330917",
    "税率": "_widget_1788417330920",
    "税额": "_widget_1788417330919",
    "价税合计": "_widget_1788417330921",
    "发票来源": "_widget_1788417330922",
    "发票票种": "_widget_1788417330923",
    "发票状态": "_widget_1788417330924",
    "是否正数发票": "_widget_1788417330925",
    "发票风险等级": "_widget_1788417330928",
    "开票人": "_widget_1788417330929",
    "备注": "_widget_1788417330930",
}

CLEAN = {
    "chinese_name": "_widget_1788417330940",
    "tax_inclusive_unit_price": "_widget_1788417330941",
    "sales_contracts": "_widget_1788417330943",
    "purchase_contracts": "_widget_1788417330944",
    "sales_contract_count": "_widget_1788417330945",
    "purchase_contract_count": "_widget_1788417330946",
    "remark_check": "_widget_1788417330947",
}

FILTER_REASON_FIELD = "_widget_1788506782183"
DUPLICATE_REASON_FIELD = "_widget_1788506782183"

TEXT_FIELDS = {
    "序号",
    "发票代码",
    "发票号码",
    "数电发票号码",
    "销方识别号",
    "销方名称",
    "购方识别号",
    "购买方名称",
    "税收分类编码",
    "特定业务类型",
    "货物或应税劳务名称",
    "规格型号",
    "单位",
    "税率",
    "发票来源",
    "发票票种",
    "发票状态",
    "是否正数发票",
    "发票风险等级",
    "开票人",
    "备注",
}
NUMBER_FIELDS = {"数量", "单价", "金额", "税额", "价税合计"}
DATE_FIELDS = {"开票日期"}

EXPECTED_HEADERS = tuple(SOURCE_TO_WIDGET)
HEADER_ALIASES = {"单价（不含税）": "单价"}
IGNORED_HEADERS = {"单价（含税）"}
