from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import uuid
from typing import Any

import requests

from .fields import APP_ID
from .service import process_task
from .settings import ConfigurationError, Settings, public_settings

LOGGER = logging.getLogger(__name__)


def _response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "isBase64Encoded": False,
        "body": json.dumps(payload, ensure_ascii=False),
    }


def _event_json(event: bytes | str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(event, dict):
        return event
    if isinstance(event, bytes):
        event = event.decode("utf-8")
    parsed = json.loads(event)
    if not isinstance(parsed, dict):
        raise ValueError("FC事件必须是JSON对象")
    return parsed


def _header(headers: dict[str, Any], name: str) -> str:
    expected = name.casefold()
    for key, value in headers.items():
        if str(key).casefold() == expected:
            return str(value)
    return ""


def _raw_body(http_event: dict[str, Any]) -> str:
    body = http_event.get("body", "")
    if not isinstance(body, str):
        body = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    if http_event.get("isBase64Encoded"):
        return base64.b64decode(body).decode("utf-8")
    return body


def verify_jdy_signature(http_event: dict[str, Any], secret: str) -> bool:
    query = http_event.get("queryParameters") or {}
    headers = http_event.get("headers") or {}
    nonce = str(query.get("nonce") or "")
    timestamp = str(query.get("timestamp") or "")
    signature = _header(headers, "X-JDY-Signature")
    if not nonce or not timestamp or not signature:
        return False
    expected = hashlib.sha1(f"{nonce}:{_raw_body(http_event)}:{secret}:{timestamp}".encode("utf-8")).hexdigest()
    return hmac.compare_digest(signature.removeprefix("sha1="), expected)


def _worker_authorized(http_event: dict[str, Any], internal_token: str) -> bool:
    authorization = _header(http_event.get("headers") or {}, "Authorization")
    return hmac.compare_digest(authorization, f"Bearer {internal_token}")


def _submit_worker(settings: Settings, task_id: str, batch_id: str) -> None:
    response = requests.post(
        settings.self_url,
        headers={
            "Authorization": f"Bearer {settings.internal_token}",
            "Content-Type": "application/json",
            "X-Fc-Invocation-Type": "Async",
            "X-Fc-Async-Task-Id": batch_id,
        },
        json={"mode": "worker", "task_id": task_id, "batch_id": batch_id},
        timeout=(0.5, 1.0),
    )
    if response.status_code not in {202, 409}:
        raise RuntimeError(f"异步任务提交失败：HTTP {response.status_code} {response.text[:300]}")


def _handle_start(http_event: dict[str, Any], settings: Settings) -> dict[str, Any]:
    if not verify_jdy_signature(http_event, settings.jdy_webhook_secret):
        return _response(401, {"status": "invalid_signature"})
    payload = json.loads(_raw_body(http_event))
    if payload.get("op") != "data_create":
        return _response(200, {"status": "ignored", "op": payload.get("op")})
    data = payload.get("data") or {}
    task_id = str(data.get("_id") or "").strip()
    if not task_id:
        return _response(400, {"status": "missing_task_id"})
    batch_id = uuid.uuid5(uuid.NAMESPACE_URL, f"{APP_ID}:{task_id}").hex
    _submit_worker(settings, task_id, batch_id)
    return _response(200, {"status": "accepted", "task_id": task_id, "batch_id": batch_id})


def _handle_worker(http_event: dict[str, Any], settings: Settings) -> dict[str, Any]:
    if not _worker_authorized(http_event, settings.internal_token):
        return _response(401, {"status": "invalid_internal_token"})
    payload = json.loads(_raw_body(http_event))
    if payload.get("mode") != "worker":
        return _response(400, {"status": "invalid_worker_payload"})
    result = process_task(settings, str(payload["task_id"]), str(payload["batch_id"]))
    return _response(200, result)


def handler(event: bytes | str | dict[str, Any], context: object) -> dict[str, Any]:
    try:
        settings = Settings.from_env()
        LOGGER.info("invoice-cleaner invoked settings=%s", public_settings(settings))
        http_event = _event_json(event)
        body = _raw_body(http_event)
        try:
            payload = json.loads(body) if body else {}
        except json.JSONDecodeError:
            payload = {}
        if payload.get("mode") == "worker":
            return _handle_worker(http_event, settings)
        return _handle_start(http_event, settings)
    except ConfigurationError as exc:
        LOGGER.error("configuration error: %s", exc)
        return _response(500, {"status": "configuration_error", "message": str(exc)})
    except Exception as exc:
        LOGGER.exception("unhandled invoice-cleaner error")
        return _response(500, {"status": "error", "message": f"{type(exc).__name__}: {str(exc)[:500]}"})
