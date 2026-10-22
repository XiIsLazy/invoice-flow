from __future__ import annotations

import unittest
import json
from pathlib import Path

from invoice_cleaner.excel_parser import parse_workbook


PINHAOZHI = Path("/Users/hengxi/Downloads/品皓智2026.6进项发票.xlsx")
SHENZHEN = Path("/Users/hengxi/Downloads/深圳格常理进项.xlsx")


class RealSampleTests(unittest.TestCase):
    @unittest.skipUnless(PINHAOZHI.exists(), "品皓智真实样例不在本机")
    def test_pinhaozhi_real_export(self) -> None:
        parsed = parse_workbook(PINHAOZHI)
        self.assertEqual(len(parsed.lines), 391)
        self.assertEqual(
            parsed.buyer_names,
            ("重庆品皓智科技有限公司", "重庆疆海物流有限公司"),
        )
        config = Path(__file__).resolve().parents[1] / "config" / "buyer_names.json"
        buyer_names = set(json.loads(config.read_text(encoding="utf-8")))
        excluded = [line for line in parsed.lines if line.buyer_name not in buyer_names]
        self.assertEqual(len(excluded), 18)
        self.assertEqual({line.buyer_name for line in excluded}, {"重庆疆海物流有限公司"})

    @unittest.skipUnless(SHENZHEN.exists(), "深圳格常理演示样例不在本机")
    def test_shenzhen_modified_header_sample(self) -> None:
        parsed = parse_workbook(SHENZHEN)
        self.assertEqual(len(parsed.lines), 165)
        self.assertEqual(parsed.buyer_names, ("深圳市格常理科技有限公司",))
        self.assertTrue(all("单价" in line.values for line in parsed.lines))


if __name__ == "__main__":
    unittest.main()
