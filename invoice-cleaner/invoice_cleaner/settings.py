from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


class ConfigurationError(RuntimeError):
    """Raised when required runtime configuration is missing or invalid."""


DEFAULT_DOWNSTREAM_URL = "https://api.pehoz.com/invoice-verification"


@dataclass(frozen=True)
class Settings:
    jdy_api_key: str
    jdy_webhook_secret: str
    internal_token: str
    self_url: str
    downstream_url: str | None
    downstream_token: str | None
    config_dir: Path
    max_file_bytes: int = 500 * 1024 * 1024
    connect_timeout_seconds: float = 5.0
    read_timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "Settings":
        env = os.environ if environ is None else environ
        required = (
            "JDY_API_KEY",
            "JDY_WEBHOOK_SECRET",
            "INVOICE_CLEANER_INTERNAL_TOKEN",
            "INVOICE_CLEANER_SELF_URL",
        )
        missing = [name for name in required if not str(env.get(name, "")).strip()]
        if missing:
            raise ConfigurationError("缺少环境变量：" + "、".join(missing))

        config_dir = Path(env.get("CONFIG_DIR", Path(__file__).resolve().parent.parent / "config"))
        return cls(
            jdy_api_key=env["JDY_API_KEY"].strip(),
            jdy_webhook_secret=env["JDY_WEBHOOK_SECRET"].strip(),
            internal_token=env["INVOICE_CLEANER_INTERNAL_TOKEN"].strip(),
            self_url=env["INVOICE_CLEANER_SELF_URL"].strip(),
            downstream_url=(env.get("DOWNSTREAM_URL") or DEFAULT_DOWNSTREAM_URL).strip() or DEFAULT_DOWNSTREAM_URL,
            downstream_token=(env.get("DOWNSTREAM_TOKEN") or "").strip() or None,
            config_dir=config_dir,
            max_file_bytes=int(env.get("MAX_FILE_BYTES", 500 * 1024 * 1024)),
            connect_timeout_seconds=float(env.get("CONNECT_TIMEOUT_SECONDS", "5")),
            read_timeout_seconds=float(env.get("READ_TIMEOUT_SECONDS", "30")),
        )

    def load_name_set(self, filename: str) -> frozenset[str]:
        path = self.config_dir / filename
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigurationError(f"无法读取名单 {path.name}: {exc}") from exc
        if not isinstance(values, list):
            raise ConfigurationError(f"名单 {path.name} 必须是 JSON 数组")
        if any(not isinstance(value, str) for value in values):
            raise ConfigurationError(f"名单 {path.name} 只能包含文本")
        if any(not value.strip() for value in values):
            raise ConfigurationError(f"名单 {path.name} 含空值")
        if any(value != value.strip() for value in values):
            raise ConfigurationError(f"名单 {path.name} 含首尾空格")
        if len(values) != len(set(values)):
            raise ConfigurationError(f"名单 {path.name} 含重复值")
        return frozenset(values)


def public_settings(settings: Settings) -> dict[str, object]:
    """Return log-safe settings without credentials or bearer tokens."""
    return {
        "self_url": settings.self_url,
        "downstream_enabled": bool(settings.downstream_url),
        "config_dir": str(settings.config_dir),
        "max_file_bytes": settings.max_file_bytes,
        "filter_source": "deployment-config",
    }
