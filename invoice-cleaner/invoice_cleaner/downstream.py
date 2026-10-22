from __future__ import annotations

import time
from typing import Any

import requests


def notify_downstream(
    url: str,
    *,
    token: str | None,
    batch_id: str,
    timeout: tuple[float, float],
    session: requests.Session | None = None,
) -> tuple[str, str]:
    client = session or requests.Session()
    close_client = session is None
    headers = {
        "Content-Type": "application/json",
        "X-Fc-Invocation-Type": "Async",
        "Idempotency-Key": batch_id,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body: dict[str, Any] = {"batchId": batch_id}
    last_error = ""
    try:
        for attempt in range(3):
            try:
                response = client.post(url, headers=headers, json=body, timeout=timeout)
                if 200 <= response.status_code < 300:
                    return "已触发", f"下游异步任务已受理，HTTP {response.status_code}"
                last_error = f"HTTP {response.status_code}: {response.text[:300]}"
            except requests.RequestException as exc:
                last_error = str(exc)
            if attempt < 2:
                time.sleep(0.5 * (2**attempt))
        return "触发失败", f"小A回调失败：{last_error}"
    finally:
        if close_client:
            client.close()
