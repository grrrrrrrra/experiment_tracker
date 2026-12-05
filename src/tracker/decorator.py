"""Декоратор `@track`: выполняет функцию как запуск эксперимента."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Mapping
from typing import Any, ParamSpec, TypeVar, overload

from tracker.api import start_run
from tracker.run import Run

P = ParamSpec("P")
R = TypeVar("R")


def _bind_params(
    signature: inspect.Signature, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> dict[str, Any]:
    bound = signature.bind_partial(*args, **kwargs)
    bound.apply_defaults()
    return {k: v for k, v in bound.arguments.items() if k not in ("self", "cls")}


def _log_result(run: Run, result: object) -> None:
    if isinstance(result, Mapping):
        for key, value in result.items():
            if isinstance(value, int | float) and not isinstance(value, bool):
                run.log_metric(str(key), value)
    elif isinstance(result, int | float) and not isinstance(result, bool):
        run.log_metric("result", result)


@overload
def track[**P, R](func: Callable[P, R], /) -> Callable[P, R]: ...


@overload
def track(
    *, project: str = ..., name: str | None = ..., log_result: bool = ...
) -> Callable[[Callable[P, R]], Callable[P, R]]: ...


def track[**P, R](
    func: Callable[P, R] | None = None,
    /,
    *,
    project: str = "default",
    name: str | None = None,
    log_result: bool = True,
) -> Callable[P, R] | Callable[[Callable[P, R]], Callable[P, R]]:
    """Оборачивает функцию в запуск: аргументы вызова → params, результат → метрики.

    Если функция возвращает число или словарь с числами, они логируются как метрики.
    Внутри функции доступны `tracker.current_run()` и `tracker.log_metric(...)`.
    """

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        signature = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            params = _bind_params(signature, args, kwargs)
            with start_run(project, params, name=name or fn.__name__) as run:
                result = fn(*args, **kwargs)
                if log_result:
                    _log_result(run, result)
                return result

        return wrapper

    return decorator(func) if func is not None else decorator
