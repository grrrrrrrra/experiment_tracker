"""Публичная точка входа: сборка приёмника по настройкам и `start_run`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tracker.config import Settings
from tracker.offline import OfflineSink
from tracker.run import Run
from tracker.sinks import FallbackSink, HttpSink, Sink


def build_sink(settings: Settings) -> Sink:
    """Офлайн-режим — только JSONL; иначе HTTP с автоматическим переходом на JSONL при сбое."""
    offline = OfflineSink(settings.offline_dir)
    if settings.offline:
        return offline
    http = HttpSink(
        settings.server_url,
        timeout=settings.timeout,
        retries=settings.retries,
        backoff=settings.backoff,
    )
    return FallbackSink(http, offline)


def start_run(
    project: str,
    params: Mapping[str, Any] | None = None,
    *,
    name: str | None = None,
    settings: Settings | None = None,
    sink: Sink | None = None,
    context: Mapping[str, Any] | None = None,
) -> Run:
    """Создаёт запуск. Использовать как `with start_run("proj", {"lr": 0.1}) as run:`."""
    cfg = settings if settings is not None else Settings.from_env()
    return Run(
        project,
        params,
        name=name,
        sink=sink if sink is not None else build_sink(cfg),
        context=context,
        batch_size=cfg.batch_size,
        flush_interval=cfg.flush_interval,
    )
