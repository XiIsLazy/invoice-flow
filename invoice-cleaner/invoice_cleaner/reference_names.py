from __future__ import annotations

from typing import Any

from .jdy_client import JiandaoyunClient, and_filter, not_empty_filter
from .settings import ConfigurationError


def _value(record: dict[str, Any], field: str) -> Any:
    value = record.get(field)
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def load_reference_names(
    client: JiandaoyunClient,
    *,
    entry_id: str,
    field: str,
    label: str,
) -> frozenset[str]:
    """全量读取名称字段，排除空值并按去除首尾空格后的文本去重。"""
    rows = client.list_data(
        entry_id,
        fields=[field],
        filters=and_filter(not_empty_filter(field)),
    )
    names = {
        str(value).strip()
        for row in rows
        if (value := _value(row, field)) is not None and str(value).strip()
    }
    if not names:
        # 不能把“名单读取失败/配置错误”误判成“所有发票均被过滤”。
        raise ConfigurationError(f"{label}未读取到任何有效名称，请检查API Key权限和来源字段")
    return frozenset(names)
