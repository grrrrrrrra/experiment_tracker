"""Настройки клиента. Читаются только из переменных окружения XT_*."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_TRUE_VALUES = {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    server_url: str = "http://localhost:8000"
    offline: bool = False
    offline_dir: Path = Path(".xt/offline")
    batch_size: int = 100
    flush_interval: float = 1.0
    timeout: float = 5.0
    retries: int = 2
    backoff: float = 0.2

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if environ is None else environ
        default = cls()
        return cls(
            server_url=env.get("XT_SERVER_URL", default.server_url),
            offline=env.get("XT_OFFLINE", "").strip().lower() in _TRUE_VALUES,
            offline_dir=Path(env.get("XT_OFFLINE_DIR", str(default.offline_dir))),
            batch_size=int(env.get("XT_BATCH_SIZE", default.batch_size)),
            flush_interval=float(env.get("XT_FLUSH_INTERVAL", default.flush_interval)),
            timeout=float(env.get("XT_TIMEOUT", default.timeout)),
            retries=int(env.get("XT_RETRIES", default.retries)),
            backoff=float(env.get("XT_BACKOFF", default.backoff)),
        )
