"""Injectable clock. The sample investigation runs the *real* pipeline under a simulated clock so
that its (clearly labelled synthetic) timeline is produced by genuine analysis events."""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

_override: contextvars.ContextVar[datetime | None] = contextvars.ContextVar("omnis_clock", default=None)
_tick: contextvars.ContextVar[int] = contextvars.ContextVar("omnis_tick", default=0)


def now() -> datetime:
    base = _override.get()
    if base is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    # advance a little on every call so ordering inside one simulated moment is preserved
    t = _tick.get() + 1
    _tick.set(t)
    return base + timedelta(seconds=2 * t)


@contextmanager
def simulated(at: datetime):
    token = _override.set(at)
    tick = _tick.set(0)
    try:
        yield
    finally:
        _override.reset(token)
        _tick.reset(tick)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None
