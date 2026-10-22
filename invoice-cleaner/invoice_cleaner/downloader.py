from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests


class DownloadError(RuntimeError):
    """Raised when an attachment cannot be downloaded safely."""


ALLOWED_HOST_SUFFIXES = (".jiandaoyun.com", ".jdycdn.com")


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == suffix[1:] or host.endswith(suffix) for suffix in ALLOWED_HOST_SUFFIXES):
        raise DownloadError("附件地址必须是简道云HTTPS地址")


def _safe_filename(name: str, order: int) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._\-\u4e00-\u9fff]+", "_", Path(name).name)
    return f"{order:02d}-{cleaned or 'invoice.xlsx'}"


def download_attachment(
    session: requests.Session,
    url: str,
    filename: str,
    destination_dir: Path,
    *,
    order: int,
    max_bytes: int,
    timeout: tuple[float, float],
) -> tuple[Path, str]:
    if not filename.lower().endswith(".xlsx"):
        raise DownloadError("仅支持.xlsx文件")
    _validate_url(url)
    current_url = url
    response: requests.Response | None = None
    for _ in range(4):
        response = session.get(current_url, stream=True, allow_redirects=False, timeout=timeout)
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise DownloadError("附件下载重定向缺少Location")
            current_url = urljoin(current_url, location)
            _validate_url(current_url)
            continue
        break
    if response is None or response.status_code >= 400:
        status = response.status_code if response is not None else "unknown"
        raise DownloadError(f"附件下载失败：HTTP {status}")

    content_length = response.headers.get("Content-Length")
    if content_length and int(content_length) > max_bytes:
        response.close()
        raise DownloadError("附件超过允许的最大大小")

    destination_dir.mkdir(parents=True, exist_ok=True)
    path = destination_dir / _safe_filename(filename, order)
    digest = hashlib.sha256()
    total = 0
    try:
        with path.open("wb") as output:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise DownloadError("附件超过允许的最大大小")
                digest.update(chunk)
                output.write(chunk)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        response.close()
    return path, digest.hexdigest()


def clear_temp_dir(path: Path) -> None:
    if path.exists() and path.name and str(path).startswith("/tmp/invoice-cleaner/"):
        shutil.rmtree(path, ignore_errors=True)
