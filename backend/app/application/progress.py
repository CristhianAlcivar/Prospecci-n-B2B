"""Live step log of a long request, so the UI can show what the agents are
doing while the answer is still being built ("leyendo el sitio web…").

The client names its request (``X-Progress-Id``), the API binds that id to the
request's context, and whoever does a slow step calls :func:`step`. The UI
polls the log by id meanwhile. Outside a tracked request every call is a no-op,
so agents and use cases report unconditionally — tests and scripts included.

Kept in process memory on purpose: the log is a courtesy that lives a few
minutes, and the API runs as one process.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator, TypeVar

T = TypeVar("T")

_TTL = 900.0  # seconds a finished log stays readable
_MAX_STEPS = 200
_MAX_DETAIL = 20

_current: ContextVar[str | None] = ContextVar("progress_id", default=None)
_lock = threading.Lock()
_logs: dict[str, dict] = {}


@contextmanager
def track(progress_id: str | None) -> Iterator[None]:
    """Report this context's steps under ``progress_id`` (None: untracked)."""
    if not progress_id:
        yield
        return
    now = time.time()
    with _lock:
        for stale in [k for k, v in _logs.items() if now - v["touched"] > _TTL]:
            del _logs[stale]
        _logs.setdefault(progress_id, {"started": now, "touched": now, "steps": []})
    token = _current.set(progress_id)
    try:
        yield
    finally:
        _current.reset(token)


# The coordinator: whatever no specialist claims is its doing.
ORCHESTRATOR = "orquestador"


def step(
    text: str,
    *,
    agent: str = ORCHESTRATOR,
    detail: list[str] | None = None,
    done: bool = False,
) -> None:
    """Record that ``agent`` is now doing ``text`` in the tracked request.

    ``detail`` is what it consulted to do so — the literal queries, URLs and
    sources — so the UI can show the work, not just a label. ``done`` marks the
    agent's last word (its result)."""
    progress_id = _current.get()
    if not progress_id or not (text or done):
        return
    now = time.time()
    with _lock:
        log = _logs.get(progress_id)
        if log is None or len(log["steps"]) >= _MAX_STEPS:
            return
        log["touched"] = now
        log["steps"].append(
            {
                "agent": agent,
                "text": text,
                "detail": [str(d)[:300] for d in (detail or []) if d][:_MAX_DETAIL],
                "done": done,
                "at": round(now - log["started"], 1),
            }
        )


def done(agent: str, text: str = "", *, detail: list[str] | None = None) -> None:
    """``agent`` finished; ``text`` is what it came back with."""
    step(text, agent=agent, detail=detail, done=True)


def current() -> list[dict]:
    """The tracked request's steps so far (empty when untracked)."""
    progress_id = _current.get()
    return steps(progress_id) if progress_id else []


def bound(fn: Callable[..., T]) -> Callable[..., T]:
    """``fn`` for a worker thread, still reporting under the caller's id —
    pool threads do not inherit the request's context on their own."""
    progress_id = _current.get()
    if not progress_id:
        return fn

    def run(*args, **kwargs) -> T:
        token = _current.set(progress_id)
        try:
            return fn(*args, **kwargs)
        finally:
            _current.reset(token)

    return run


def steps(progress_id: str) -> list[dict]:
    """``[{agent, text, detail, done, at}]`` so far (``at``: seconds since the
    request started)."""
    with _lock:
        log = _logs.get(progress_id)
        return list(log["steps"]) if log else []
