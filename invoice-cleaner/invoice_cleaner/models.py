from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal


@dataclass(frozen=True)
class Attachment:
    order: int
    group: str
    file_id: str
    name: str
    url: str
    size: int | None = None


@dataclass
class ParsedLine:
    excel_row: int
    values: dict[str, Any]
    invalid_fields: set[str] = field(default_factory=set)

    @property
    def invoice_number(self) -> str:
        return str(self.values.get("数电发票号码") or "").strip()

    @property
    def buyer_name(self) -> str:
        return str(self.values.get("购买方名称") or "").strip()

    @property
    def seller_name(self) -> str:
        return str(self.values.get("销方名称") or "").strip()


@dataclass
class ParsedWorkbook:
    path: Path
    lines: list[ParsedLine]
    buyer_names: tuple[str, ...]

    @property
    def buyer_name(self) -> str:
        """Human-readable file summary; filtering is performed per invoice."""
        return "、".join(self.buyer_names)


@dataclass
class CleanedLine:
    parsed: ParsedLine
    invoice_line_order: int
    business_key: str
    chinese_name: str | None
    tax_inclusive_unit_price: Decimal | None
    sales_contracts: list[str]
    purchase_contracts: list[str]
    remark_check: Literal["正常", "格式异常", "缺失"]
    clean_result: Literal["正常", "异常"]
    alerts: list[str]
    information: list[str]


@dataclass
class FileCounters:
    invoice_total: int = 0
    invoice_new: int = 0
    invoice_filtered: int = 0
    invoice_duplicate: int = 0
    line_total: int = 0
    line_new: int = 0
    line_filtered: int = 0
    line_duplicate: int = 0
    line_abnormal: int = 0

    def validate(self) -> None:
        if self.invoice_total != self.invoice_new + self.invoice_filtered + self.invoice_duplicate:
            raise ValueError("发票数量不平：原始 != 新增 + 过滤 + 重复")
        if self.line_total != self.line_new + self.line_filtered + self.line_duplicate:
            raise ValueError("明细数量不平：原始 != 新增 + 过滤 + 重复")

    def add(self, other: "FileCounters") -> None:
        for name in self.__dataclass_fields__:
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass
class ClassifiedInvoice:
    category: Literal["new", "filtered", "duplicate"]
    lines: list[ParsedLine]
    reason: str | None = None
    duplicate_source: Literal["file", "history", "batch"] | None = None


@dataclass
class FileProcessResult:
    attachment: Attachment
    status: Literal["待处理", "处理中", "成功", "重复文件", "失败"]
    sha256: str = ""
    buyer_name: str = ""
    counters: FileCounters = field(default_factory=FileCounters)
    summary: str = ""
    started_at: str = ""
    completed_at: str = ""
