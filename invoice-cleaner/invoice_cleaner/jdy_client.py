from __future__ import annotations

import time
from typing import Any, Iterable

import requests


class JiandaoyunError(RuntimeError):
    """Raised when the Jiandaoyun API returns an unusable response."""


class JiandaoyunClient:
    BASE_URL = "https://api.jiandaoyun.com/api/v5/app/entry/data"

    def __init__(
        self,
        api_key: str,
        app_id: str,
        *,
        connect_timeout: float = 5.0,
        read_timeout: float = 30.0,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = api_key
        self.app_id = app_id
        self.timeout = (connect_timeout, read_timeout)
        self.session = session or requests.Session()

    def _request(self, route: str, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last_error: Exception | None = None
        for attempt in range(4):
            try:
                response = self.session.post(
                    f"{self.BASE_URL}/{route}", headers=headers, json=body, timeout=self.timeout
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt == 3:
                    break
                time.sleep(0.25 * (2**attempt))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                last_error = JiandaoyunError(f"HTTP {response.status_code}: {response.text[:300]}")
                if attempt == 3:
                    break
                time.sleep(0.25 * (2**attempt))
                continue
            if response.status_code >= 400:
                raise JiandaoyunError(f"HTTP {response.status_code}: {response.text[:1000]}")
            try:
                payload = response.json()
            except ValueError as exc:
                raise JiandaoyunError("API响应不是有效JSON") from exc
            if not isinstance(payload, dict):
                raise JiandaoyunError("API响应不是JSON对象")
            return payload
        raise JiandaoyunError(f"简道云API调用失败：{last_error}") from last_error

    def list_data(
        self,
        entry_id: str,
        *,
        fields: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        max_records: int | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            body: dict[str, Any] = {"app_id": self.app_id, "entry_id": entry_id, "limit": 100}
            if cursor:
                body["data_id"] = cursor
            if fields:
                body["fields"] = fields
            if filters:
                body["filter"] = filters
            payload = self._request("list", body)
            page = payload.get("data", payload.get("data_list", []))
            if not isinstance(page, list):
                raise JiandaoyunError("查询多条数据响应缺少data数组")
            rows.extend(row for row in page if isinstance(row, dict))
            if max_records is not None and len(rows) >= max_records:
                return rows[:max_records]
            if len(page) < 100:
                return rows
            cursor = str(page[-1].get("_id") or "")
            if not cursor:
                raise JiandaoyunError("分页响应缺少最后一条数据ID")

    def get_data(self, entry_id: str, data_id: str, fields: list[str] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"app_id": self.app_id, "entry_id": entry_id, "data_id": data_id}
        if fields:
            body["fields"] = fields
        payload = self._request("get", body)
        record = payload.get("data", payload)
        if not isinstance(record, dict) or not record:
            raise JiandaoyunError(f"数据ID {data_id} 查询结果为空或格式错误")
        return record

    def batch_create(
        self,
        entry_id: str,
        data_list: list[dict[str, Any]],
        *,
        transaction_id_prefix: str,
        is_start_workflow: bool = False,
    ) -> list[str]:
        success_ids: list[str] = []
        for chunk_index in range(0, len(data_list), 100):
            chunk = data_list[chunk_index : chunk_index + 100]
            transaction_id = f"{transaction_id_prefix}-{chunk_index // 100:04d}"
            payload = self._request(
                "batch_create",
                {
                    "app_id": self.app_id,
                    "entry_id": entry_id,
                    "transaction_id": transaction_id,
                    "data_list": chunk,
                    "is_start_workflow": is_start_workflow,
                },
            )
            result = payload.get("data", payload)
            if not isinstance(result, dict):
                raise JiandaoyunError("批量新增响应格式错误")
            count = int(result.get("success_count", -1))
            ids = result.get("success_ids", [])
            if count != len(chunk) or not isinstance(ids, list):
                raise JiandaoyunError(
                    f"批量新增不完整：请求{len(chunk)}条，成功{count}条，transaction_id={transaction_id}"
                )
            success_ids.extend(str(value) for value in ids)
        return success_ids

    def update_data(self, entry_id: str, data_id: str, data: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "update",
            {"app_id": self.app_id, "entry_id": entry_id, "data_id": data_id, "data": data},
        )


def eq_filter(field: str, value: object, field_type: str = "text") -> dict[str, Any]:
    return {"field": field, "type": field_type, "method": "eq", "value": [value]}


def in_filter(field: str, values: Iterable[object], field_type: str = "text") -> dict[str, Any]:
    return {"field": field, "type": field_type, "method": "in", "value": list(values)}


def not_empty_filter(field: str, field_type: str = "text") -> dict[str, Any]:
    return {"field": field, "type": field_type, "method": "not_empty"}


def and_filter(*conditions: dict[str, Any]) -> dict[str, Any]:
    return {"rel": "and", "cond": list(conditions)}
