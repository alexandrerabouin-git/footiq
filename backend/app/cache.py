"""In-memory caches, dropped as soon as a session commits a change.

Valid for the single uvicorn process of this project. Restart the backend after
editing the database by hand.
"""

import functools
import gzip
import hashlib
import json
import threading
from collections import OrderedDict
from collections.abc import Callable
from weakref import WeakKeyDictionary

from fastapi import Request, Response
from sqlalchemy import event
from sqlalchemy.orm import Session

MAX_RESPONSES = 256

_generation = 0
_lock = threading.Lock()
_key_locks: dict[tuple, threading.Lock] = {}
_responses: OrderedDict[tuple, tuple[int, bytes, str]] = OrderedDict()


@event.listens_for(Session, "after_flush")
def _mark_changed(session, _flush_context) -> None:
    session.info["changed"] = True


@event.listens_for(Session, "after_commit")
def _invalidate(session) -> None:
    global _generation
    if session.info.pop("changed", False):
        with _lock:
            _generation += 1


def invalidate_all() -> None:
    """Forget every cached result: data changed outside SQLAlchemy (dbt tables)."""
    global _generation
    with _lock:
        _generation += 1


@event.listens_for(Session, "after_rollback")
def _forget(session) -> None:
    session.info.pop("changed", None)


def cached_by_session(function: Callable) -> Callable:
    """Cache ``function(session, key)`` per database until the next commit."""
    results: WeakKeyDictionary = WeakKeyDictionary()
    lock = threading.RLock()

    @functools.wraps(function)
    def wrapper(session: Session, key: str):
        with lock:
            by_key = results.setdefault(session.get_bind(), {})
            generation = _generation
            saved = by_key.get(key)
            if saved is not None and saved[0] == generation:
                return saved[1]
            value = function(session, key)
            by_key[key] = (generation, value)
            return value

    return wrapper


def _load(key: tuple, build: Callable[[], dict]) -> tuple[bytes, str]:
    with _lock:
        key_lock = _key_locks.setdefault(key, threading.Lock())
    try:
        # Simultaneous requests for the same data share one computation.
        with key_lock:
            with _lock:
                generation = _generation
                saved = _responses.get(key)
                if saved is not None and saved[0] == generation:
                    _responses.move_to_end(key)
                    return saved[1], saved[2]
            content = json.dumps(
                build(), ensure_ascii=False, separators=(",", ":")
            ).encode()
            body = gzip.compress(content, compresslevel=5, mtime=0)
            etag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
            with _lock:
                _responses[key] = (generation, body, etag)
                _responses.move_to_end(key)
                while len(_responses) > MAX_RESPONSES:
                    _responses.popitem(last=False)
            return body, etag
    finally:
        with _lock:
            if not key_lock.locked():
                _key_locks.pop(key, None)


def cached_response(
    request: Request, key: tuple, build: Callable[[], dict]
) -> Response:
    """Serve ``build()`` as JSON, compressed and revalidated with an ETag."""
    body, etag = _load(key, build)
    headers = {
        "ETag": etag,
        "Cache-Control": "no-cache",
        "Vary": "Accept-Encoding",
    }
    if request.headers.get("if-none-match", "").removeprefix("W/") == etag:
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers["Content-Encoding"] = "gzip"
    else:
        body = gzip.decompress(body)
    return Response(body, media_type="application/json", headers=headers)
