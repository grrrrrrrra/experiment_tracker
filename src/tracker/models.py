"""Базовые типы клиента и приведение значений к JSON-совместимому виду."""

from __future__ import annotations

import math
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class RunStatus(StrEnum):
    RUNNING = "RUNNING"
    FINISHED = "FINISHED"
    FAILED = "FAILED"
    KILLED = "KILLED"


@dataclass(frozen=True, slots=True)
class Metric:
    key: str
    value: float
    step: int
    ts: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Metric:
        return cls(
            key=str(data["key"]),
            value=float(data["value"]),
            step=int(data["step"]),
            ts=float(data["ts"]),
        )


@dataclass(frozen=True, slots=True)
class RunInfo:
    id: str
    project: str
    name: str | None
    params: dict[str, Any]
    context: dict[str, Any]
    started_at: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RunInfo:
        return cls(
            id=str(data["id"]),
            project=str(data["project"]),
            name=data.get("name"),
            params=dict(data.get("params") or {}),
            context=dict(data.get("context") or {}),
            started_at=float(data["started_at"]),
        )


def to_jsonable(value: Any) -> Any:
    """Приводит значение к виду, который безопасно сериализуется в строгий JSON.

    NaN/inf превращаются в строки (строгий JSON их не допускает), numpy-скаляры —
    в обычные числа, всё неизвестное — в `str(value)`.
    """
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, Mapping):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [to_jsonable(v) for v in value]
    item = getattr(value, "item", None)  # numpy-скаляры
    if callable(item):
        with suppress(TypeError, ValueError):
            return to_jsonable(item())
    return str(value)
