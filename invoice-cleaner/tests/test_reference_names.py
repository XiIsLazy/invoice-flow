from __future__ import annotations

import pytest

from invoice_cleaner.reference_names import load_reference_names
from invoice_cleaner.settings import ConfigurationError


class FakeClient:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict[str, object]]] = []

    def list_data(self, entry_id: str, **kwargs: object) -> list[dict[str, object]]:
        self.calls.append((entry_id, kwargs))
        return self.rows


def test_reference_names_strip_blanks_and_deduplicate() -> None:
    field = "name"
    client = FakeClient(
        [
            {field: "供应商A"},
            {field: " 供应商A "},
            {field: {"value": "供应商B"}},
            {field: "   "},
            {field: None},
        ]
    )

    names = load_reference_names(client, entry_id="suppliers", field=field, label="供应商名单")  # type: ignore[arg-type]

    assert names == frozenset({"供应商A", "供应商B"})
    assert client.calls[0][1]["fields"] == [field]
    assert client.calls[0][1]["filters"] == {
        "rel": "and",
        "cond": [{"field": field, "type": "text", "method": "not_empty"}],
    }


def test_reference_names_reject_empty_result() -> None:
    client = FakeClient([{"name": "  "}, {"name": None}])
    with pytest.raises(ConfigurationError, match="未读取到任何有效名称"):
        load_reference_names(client, entry_id="buyers", field="name", label="购买方名单")  # type: ignore[arg-type]
