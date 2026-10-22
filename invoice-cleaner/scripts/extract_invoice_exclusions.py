"""Extract the user-provided exclusion workbook without changing the source."""
import argparse
import json
import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from invoice_cleaner.cleaner import extract_chinese_name

parser = argparse.ArgumentParser()
parser.add_argument("source")
parser.add_argument("output")
args = parser.parse_args()
book = load_workbook(args.source, read_only=True, data_only=True)
products: dict[str, dict] = {}
sellers: list[dict] = []
original_count = 0
try:
    for sheet in book:
        for row_number, row in enumerate(sheet.values, 1):
            if row_number == 2 and row[0]:
                sellers.append({"销方名称": str(row[0]).strip(), "启用": "是", "过滤说明": str(row[1] or "")})
            for cell in row:
                if not isinstance(cell, str) or not cell.strip().startswith(("*", "＊")):
                    continue
                original_count += 1
                name = extract_chinese_name(cell)
                if not name:
                    raise ValueError(f"{sheet.title}第{row_number}行无法提取中文名")
                record = products.setdefault(name, {"商品中文名": name, "启用": "是", "原始开票名称": [], "源Excel行号": []})
                if cell not in record["原始开票名称"]:
                    record["原始开票名称"].append(cell)
                record["源Excel行号"].append(row_number)
finally:
    book.close()
data = {"source": args.source, "original_count": original_count, "products": list(products.values()), "sellers": sellers}
Path(args.output).parent.mkdir(parents=True, exist_ok=True)
Path(args.output).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"原始名称条数": original_count, "去重商品中文名": len(products), "特例销方": sellers,
                  "较短提取结果": [name for name in products if name[:1].isdigit()]}, ensure_ascii=False))
