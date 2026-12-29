"""Local v0.2.0 feature modules loaded by the Kayock Hub.

Each module exposes ``handle(method, path, body, headers, ctx)`` and returns
``(status, content_type, body_bytes)`` for paths it owns, or ``None``. Modules
may also expose ``tick(ctx)`` for local scheduled work. A broken optional
module is skipped with a log message so core household functions stay up.
"""
from __future__ import annotations

import importlib
import pkgutil
import sys
from types import ModuleType
from typing import Any

MODULES: list[ModuleType] = []
_LOADED = False


def _load() -> None:
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda x: x.name):
        if info.name in ("common",):
            continue
        try:
            MODULES.append(importlib.import_module(f"{__name__}.{info.name}"))
        except Exception as exc:  # keep the rest of the hub available
            sys.stderr.write(f"[kayock-extras] skipped {info.name}: {type(exc).__name__}: {exc}\n")
            sys.stderr.flush()


def dispatch(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
             ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    _load()
    for mod in MODULES:
        fn = getattr(mod, "handle", None)
        if fn is None:
            continue
        try:
            res = fn(method, path, body, headers, ctx)
        except Exception as exc:  # one optional module must not break core routes
            sys.stderr.write(f"[kayock-extras] handle {mod.__name__} failed: {type(exc).__name__}: {exc}\n")
            sys.stderr.flush()
            continue
        if res is not None:
            return res
    return None


def tick(ctx: dict[str, Any]) -> None:
    _load()
    for mod in MODULES:
        fn = getattr(mod, "tick", None)
        if fn is None:
            continue
        try:
            fn(ctx)
        except Exception as exc:
            sys.stderr.write(f"[kayock-extras] tick {mod.__name__} failed: {type(exc).__name__}: {exc}\n")
            sys.stderr.flush()


def loaded_names() -> list[str]:
    _load()
    return [m.__name__.rsplit(".", 1)[-1] for m in MODULES]
