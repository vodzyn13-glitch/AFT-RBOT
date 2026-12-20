"""ΛΞTHERBØT AETHER GUARD — Adaptive Resource Protection System.

Designed specifically for low-memory environments (FadeHost 256 MB RAM):
1. Smart Render Queue: `asyncio.Semaphore(1)` + bounded waiting queue (`MAX_QUEUE_WAIT = 5`).
   Never blocks the Discord event loop and always releases locks safely.
2. Smart Image Render Cache: bounded TTL byte cache (`max_entries=12`, `max_total_bytes=12 MB`,
   default `TTL=180s`). Stores ONLY final compressed GIF/PNG bytes (never Pillow objects).
3. Throttled Selective Memory Cleanup: `gc.collect()` + optional Linux `malloc_trim(0)`
   with safe fallback (throttled so concurrent bursts don't thrash GC).
4. Lightweight Developer Resource Monitor: RAM (`VmRSS`), Peak RAM (`VmHWM`), CPU time,
   active asyncio tasks, render queue status, cache hit/miss stats, uptime & warning levels.
"""
from __future__ import annotations

import asyncio
import collections
import ctypes
import gc
import hashlib
import io
import json
import os
import resource
import threading
import time
from typing import Any, Callable

# Tuneable limits for 256 MB FadeHost Free tier
RAM_LIMIT_MB = 256.0
RAM_WARN_MB = 190.0
RAM_CRIT_MB = 225.0

MAX_QUEUE_WAIT = 5
QUEUE_WAIT_TIMEOUT = 45.0                 # max seconds a queued render may wait for Semaphore(1)
CACHE_MAX_ENTRIES = 12
CACHE_MAX_TOTAL_BYTES = 12 * 1024 * 1024  # 12 MB total compressed bytes cap
CACHE_DEFAULT_TTL = 180.0                 # 3 minutes
TRIM_MIN_INTERVAL = 2.0                   # throttle gc/malloc_trim bursts

_START_TIME = time.monotonic()
_TRIM_LOCK = threading.Lock()
_LAST_TRIM_TS = 0.0

# Guarded render queue state (lazily bound to running event loop)
_SEM_BY_LOOP: dict[int, asyncio.Semaphore] = {}
_QUEUE_STATE_LOCK = threading.Lock()
_ACTIVE_RENDERS = 0
_WAITING_RENDERS = 0
_MAX_QUEUE_DEPTH = 0
_TOTAL_RENDERS = 0
_TOTAL_REJECTED = 0
_TOTAL_CANCELLED = 0
_SINGLE_FLIGHT_HITS = 0
_LAST_RENDER_MS = 0.0
_MAX_RENDER_MS = 0.0
_SUM_RENDER_MS = 0.0
_LAST_RENDER_TAG = "-"
_LAST_QUEUE_MS = 0.0
_MAX_QUEUE_MS = 0.0
_SUM_QUEUE_MS = 0.0
_LAST_UPLOAD_MS = 0.0
_MAX_UPLOAD_MS = 0.0
_SUM_UPLOAD_MS = 0.0
_LAST_UPLOAD_BYTES = 0
_SUM_UPLOAD_BYTES = 0
_UPLOAD_COUNT = 0
_UPLOAD_FAILURES = 0
_PERF_HISTORY: collections.deque = collections.deque(maxlen=10)
_INFLIGHT_BY_KEY: dict[tuple[int, str], asyncio.Future] = {}

# Bounded OrderedDict LRU + TTL byte cache
_CACHE_LOCK = threading.Lock()
_RENDER_CACHE: collections.OrderedDict[str, tuple[float, bytes]] = collections.OrderedDict()
_CACHE_BYTES = 0
_CACHE_HITS = 0
_CACHE_MISSES = 0
_CACHE_EVICTIONS = 0


class RenderQueueFullError(RuntimeError):
    """Raised when more than MAX_QUEUE_WAIT heavy render requests are already waiting."""


class RenderQueueTimeoutError(RenderQueueFullError):
    """Raised when a queued render exceeds QUEUE_WAIT_TIMEOUT while waiting for Semaphore(1)."""


def hash_bytes(data: bytes | None) -> str:
    """Return stable 16-hex SHA-256 content hash for bytes (empty string if None/empty)."""
    if not data:
        return ""
    return hashlib.sha256(data).hexdigest()[:16]


def _get_loop_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    lid = id(loop)
    sem = _SEM_BY_LOOP.get(lid)
    if sem is None:
        if len(_SEM_BY_LOOP) > 4:
            _SEM_BY_LOOP.clear()
        sem = asyncio.Semaphore(1)
        _SEM_BY_LOOP[lid] = sem
    return sem


def make_cache_key(card_type: str, user_id: int | str, payload: Any) -> str:
    """Build deterministic short cache key from card type, user id, and serialized data."""
    try:
        raw = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    except Exception:
        raw = repr(payload)
    digest = hashlib.blake2b(raw.encode("utf-8", errors="ignore"), digest_size=12).hexdigest()
    return f"{card_type}:{user_id}:{digest}"


def _evict_expired_locked(now: float) -> None:
    global _CACHE_BYTES, _CACHE_EVICTIONS
    expired = [k for k, (exp, _) in _RENDER_CACHE.items() if exp <= now]
    for k in expired:
        _, b = _RENDER_CACHE.pop(k)
        _CACHE_BYTES = max(0, _CACHE_BYTES - len(b))
        _CACHE_EVICTIONS += 1


def cache_get(key: str) -> bytes | None:
    global _CACHE_HITS, _CACHE_MISSES
    now = time.monotonic()
    with _CACHE_LOCK:
        _evict_expired_locked(now)
        entry = _RENDER_CACHE.get(key)
        if entry is None:
            _CACHE_MISSES += 1
            return None
        _CACHE_HITS += 1
        _RENDER_CACHE.move_to_end(key)
        return entry[1]


def cache_put(key: str, data: bytes, ttl: float = CACHE_DEFAULT_TTL) -> None:
    global _CACHE_BYTES, _CACHE_EVICTIONS
    if not data or len(data) > (CACHE_MAX_TOTAL_BYTES // 2):
        return
    now = time.monotonic()
    with _CACHE_LOCK:
        _evict_expired_locked(now)
        if key in _RENDER_CACHE:
            _, old = _RENDER_CACHE.pop(key)
            _CACHE_BYTES = max(0, _CACHE_BYTES - len(old))
        while _RENDER_CACHE and (
            len(_RENDER_CACHE) >= CACHE_MAX_ENTRIES
            or _CACHE_BYTES + len(data) > CACHE_MAX_TOTAL_BYTES
        ):
            _, oldest = _RENDER_CACHE.popitem(last=False)
            _CACHE_BYTES = max(0, _CACHE_BYTES - len(oldest))
            _CACHE_EVICTIONS += 1
        _RENDER_CACHE[key] = (now + max(10.0, float(ttl)), data)
        _CACHE_BYTES += len(data)


def cache_clear() -> None:
    global _CACHE_BYTES
    with _CACHE_LOCK:
        _RENDER_CACHE.clear()
        _CACHE_BYTES = 0


def record_upload_ms(duration_ms: float, size_bytes: int = 0, failed: bool = False) -> None:
    """Record Discord GIF upload latency, file size, and failure count separately from render time."""
    global _LAST_UPLOAD_MS, _MAX_UPLOAD_MS, _SUM_UPLOAD_MS, _LAST_UPLOAD_BYTES, _SUM_UPLOAD_BYTES, _UPLOAD_COUNT, _UPLOAD_FAILURES
    with _QUEUE_STATE_LOCK:
        if failed:
            _UPLOAD_FAILURES += 1
            return
        if duration_ms < 0:
            return
        _LAST_UPLOAD_MS = float(duration_ms)
        _SUM_UPLOAD_MS += float(duration_ms)
        _UPLOAD_COUNT += 1
        if duration_ms > _MAX_UPLOAD_MS:
            _MAX_UPLOAD_MS = float(duration_ms)
        if size_bytes > 0:
            _LAST_UPLOAD_BYTES = int(size_bytes)
            _SUM_UPLOAD_BYTES += int(size_bytes)


def trim_memory(force: bool = False) -> bool:
    """Selectively run `gc.collect()` + best-effort Linux `malloc_trim(0)` (throttled)."""
    global _LAST_TRIM_TS
    now = time.monotonic()
    with _TRIM_LOCK:
        if not force and (now - _LAST_TRIM_TS) < TRIM_MIN_INTERVAL:
            return False
        _LAST_TRIM_TS = now
    try:
        gc.collect()
    except Exception:
        pass
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.malloc_trim(0)
    except Exception:
        pass
    return True


def _extract_bytes(result: Any) -> bytes | None:
    if result is None:
        return None
    if isinstance(result, (bytes, bytearray)):
        return bytes(result)
    if isinstance(result, io.BytesIO):
        return result.getvalue()
    return None


async def run_guarded_render(
    render_fn: Callable,
    *args: Any,
    cache_key: str | None = None,
    ttl: float = CACHE_DEFAULT_TTL,
    wait_timeout: float = QUEUE_WAIT_TIMEOUT,
    **kwargs: Any,
) -> io.BytesIO | None:
    """Run a heavy Pillow/GIF render through Smart Cache + Semaphore(1) bounded queue.

    Returns a fresh `io.BytesIO` buffer (or `None` if `render_fn` returns `None`).
    Raises `RenderQueueFullError` if more than `MAX_QUEUE_WAIT` renders are waiting.
    """
    global _ACTIVE_RENDERS, _WAITING_RENDERS, _MAX_QUEUE_DEPTH, _TOTAL_RENDERS, _TOTAL_REJECTED, _TOTAL_CANCELLED, _SINGLE_FLIGHT_HITS, _LAST_RENDER_MS, _MAX_RENDER_MS, _SUM_RENDER_MS, _LAST_RENDER_TAG, _LAST_QUEUE_MS, _MAX_QUEUE_MS, _SUM_QUEUE_MS

    if cache_key:
        hit = cache_get(cache_key)
        if hit is not None:
            out = io.BytesIO(hit)
            out.seek(0)
            return out

    # Single-Flight: coalesce identical concurrent requests (strictly keyed by loop + cache_key)
    loop = asyncio.get_running_loop()
    sf_key = (id(loop), cache_key) if cache_key else None
    leader_fut: asyncio.Future | None = None
    if sf_key is not None:
        existing_fut = _INFLIGHT_BY_KEY.get(sf_key)
        if existing_fut is not None and not existing_fut.done():
            with _QUEUE_STATE_LOCK:
                _SINGLE_FLIGHT_HITS += 1
            try:
                shared_raw = await asyncio.wait_for(
                    asyncio.shield(existing_fut),
                    timeout=max(0.01, float(wait_timeout)),
                )
            except asyncio.TimeoutError:
                with _QUEUE_STATE_LOCK:
                    _TOTAL_REJECTED += 1
                raise RenderQueueTimeoutError(
                    f"⏳ Waktu tunggu antrean render habis ({wait_timeout:.1f}d). Coba lagi beberapa saat!"
                ) from None
            if shared_raw is None:
                return None
            out = io.BytesIO(shared_raw)
            out.seek(0)
            return out
        leader_fut = loop.create_future()
        def _consume_leader_exc(_f: asyncio.Future) -> None:
            if not _f.cancelled():
                _f.exception()
        leader_fut.add_done_callback(_consume_leader_exc)
        _INFLIGHT_BY_KEY[sf_key] = leader_fut

    with _QUEUE_STATE_LOCK:
        if _WAITING_RENDERS >= MAX_QUEUE_WAIT:
            _TOTAL_REJECTED += 1
            if sf_key is not None and _INFLIGHT_BY_KEY.get(sf_key) is leader_fut:
                _INFLIGHT_BY_KEY.pop(sf_key, None)
            if leader_fut is not None and not leader_fut.done():
                leader_fut.cancel()
            raise RenderQueueFullError(
                f"⏳ Antrean render sedang penuh ({_WAITING_RENDERS}/{MAX_QUEUE_WAIT} menunggu). Coba lagi beberapa detik lagi!"
            )
        _WAITING_RENDERS += 1
        if _WAITING_RENDERS > _MAX_QUEUE_DEPTH:
            _MAX_QUEUE_DEPTH = _WAITING_RENDERS

    sem = _get_loop_semaphore()
    acquired = False
    _t_queue_start = time.perf_counter()
    try:
        try:
            await asyncio.wait_for(sem.acquire(), timeout=max(0.01, float(wait_timeout)))
            acquired = True
        except asyncio.TimeoutError:
            with _QUEUE_STATE_LOCK:
                _TOTAL_REJECTED += 1
            err = RenderQueueTimeoutError(
                f"⏳ Waktu tunggu antrean render habis ({wait_timeout:.1f}d). Coba lagi beberapa saat!"
            )
            if leader_fut is not None and not leader_fut.done():
                leader_fut.set_exception(err)
            raise err from None
        except asyncio.CancelledError:
            with _QUEUE_STATE_LOCK:
                _TOTAL_CANCELLED += 1
            raise
        _q_ms = (time.perf_counter() - _t_queue_start) * 1000.0
        with _QUEUE_STATE_LOCK:
            _WAITING_RENDERS = max(0, _WAITING_RENDERS - 1)
            _ACTIVE_RENDERS += 1
            _TOTAL_RENDERS += 1
            _LAST_QUEUE_MS = _q_ms
            _SUM_QUEUE_MS += _q_ms
            if _q_ms > _MAX_QUEUE_MS:
                _MAX_QUEUE_MS = _q_ms
        try:
            _t_start = time.perf_counter()
            res = await asyncio.to_thread(render_fn, *args, **kwargs)
            _dt_ms = (time.perf_counter() - _t_start) * 1000.0
            raw = _extract_bytes(res)
            _tag = (cache_key.split(":", 1)[0] if cache_key else getattr(render_fn, "__name__", "render"))
            with _QUEUE_STATE_LOCK:
                _LAST_RENDER_MS = _dt_ms
                _SUM_RENDER_MS += _dt_ms
                if _dt_ms > _MAX_RENDER_MS:
                    _MAX_RENDER_MS = _dt_ms
                _LAST_RENDER_TAG = _tag
                _PERF_HISTORY.append((_tag, round(_dt_ms, 1), round(_q_ms, 1), round(len(raw or b"") / 1024.0, 1)))
            if raw is None:
                if leader_fut is not None and not leader_fut.done():
                    leader_fut.set_result(None)
                return None
            if cache_key:
                cache_put(cache_key, raw, ttl=ttl)
            if leader_fut is not None and not leader_fut.done():
                leader_fut.set_result(raw)
            out = io.BytesIO(raw)
            out.seek(0)
            return out
        except asyncio.CancelledError:
            with _QUEUE_STATE_LOCK:
                _TOTAL_CANCELLED += 1
            raise
        except BaseException as _exc:
            if leader_fut is not None and not leader_fut.done():
                leader_fut.set_exception(_exc)
            raise
        finally:
            with _QUEUE_STATE_LOCK:
                _ACTIVE_RENDERS = max(0, _ACTIVE_RENDERS - 1)
            trim_memory()
    finally:
        if sf_key is not None and _INFLIGHT_BY_KEY.get(sf_key) is leader_fut:
            _INFLIGHT_BY_KEY.pop(sf_key, None)
        if leader_fut is not None and not leader_fut.done():
            leader_fut.cancel()
        if acquired:
            sem.release()
        else:
            with _QUEUE_STATE_LOCK:
                _WAITING_RENDERS = max(0, _WAITING_RENDERS - 1)


def get_ram_mb() -> tuple[float, float]:
    """Return (current_rss_mb, peak_rss_mb) using `/proc/self/status` with rusage fallback."""
    cur_mb = 0.0
    peak_mb = 0.0
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    cur_mb = int(line.split()[1]) / 1024.0
                elif line.startswith("VmHWM:"):
                    peak_mb = int(line.split()[1]) / 1024.0
    except Exception:
        pass
    if peak_mb <= 0.0:
        peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    if cur_mb <= 0.0:
        cur_mb = peak_mb
    return cur_mb, peak_mb


def get_resource_snapshot() -> dict[str, Any]:
    """Return lightweight monitoring snapshot for Developer Console / `!guardstatus`."""
    cur_mb, peak_mb = get_ram_mb()
    try:
        cpu_s = time.process_time()
    except Exception:
        cpu_s = 0.0
    try:
        load_1m = os.getloadavg()[0]
    except Exception:
        load_1m = 0.0
    try:
        tasks_cnt = len(asyncio.all_tasks())
    except RuntimeError:
        tasks_cnt = 0

    with _CACHE_LOCK:
        _evict_expired_locked(time.monotonic())
        c_entries = len(_RENDER_CACHE)
        c_bytes = _CACHE_BYTES
        c_hits = _CACHE_HITS
        c_misses = _CACHE_MISSES
        c_evict = _CACHE_EVICTIONS

    with _QUEUE_STATE_LOCK:
        q_active = _ACTIVE_RENDERS
        q_wait = _WAITING_RENDERS
        q_total = _TOTAL_RENDERS
        q_rej = _TOTAL_REJECTED
        q_canc = _TOTAL_CANCELLED
        q_max_d = _MAX_QUEUE_DEPTH
        sf_hits = _SINGLE_FLIGHT_HITS
        r_last = _LAST_RENDER_MS
        r_max = _MAX_RENDER_MS
        r_avg = (_SUM_RENDER_MS / q_total) if q_total > 0 else 0.0
        r_tag = _LAST_RENDER_TAG
        qw_last = _LAST_QUEUE_MS
        qw_max = _MAX_QUEUE_MS
        qw_avg = (_SUM_QUEUE_MS / q_total) if q_total > 0 else 0.0
        up_last = _LAST_UPLOAD_MS
        up_max = _MAX_UPLOAD_MS
        up_avg = (_SUM_UPLOAD_MS / _UPLOAD_COUNT) if _UPLOAD_COUNT > 0 else 0.0
        up_cnt = _UPLOAD_COUNT
        up_fail = _UPLOAD_FAILURES
        up_last_kb = round(_LAST_UPLOAD_BYTES / 1024.0, 1)
        up_avg_kb = round((_SUM_UPLOAD_BYTES / _UPLOAD_COUNT) / 1024.0, 1) if _UPLOAD_COUNT > 0 else 0.0
        hist_recent = list(_PERF_HISTORY)[-3:]

    if cur_mb >= RAM_CRIT_MB:
        status = "CRITICAL"
    elif cur_mb >= RAM_WARN_MB:
        status = "WARNING"
    else:
        status = "HEALTHY"

    uptime_s = max(0, int(time.monotonic() - _START_TIME))
    return {
        "ram_mb": round(cur_mb, 1),
        "peak_ram_mb": round(peak_mb, 1),
        "ram_limit_mb": RAM_LIMIT_MB,
        "cpu_time_s": round(cpu_s, 2),
        "load_1m": round(load_1m, 2),
        "active_tasks": tasks_cnt,
        "queue_active": q_active,
        "queue_waiting": q_wait,
        "queue_max_wait": MAX_QUEUE_WAIT,
        "queue_total": q_total,
        "queue_rejected": q_rej,
        "queue_cancelled": q_canc,
        "queue_max_depth": q_max_d,
        "single_flight_hits": sf_hits,
        "cache_evictions": c_evict,
        "render_last_ms": round(r_last, 1),
        "render_avg_ms": round(r_avg, 1),
        "render_max_ms": round(r_max, 1),
        "render_last_tag": r_tag,
        "queue_wait_last_ms": round(qw_last, 1),
        "queue_wait_avg_ms": round(qw_avg, 1),
        "queue_wait_max_ms": round(qw_max, 1),
        "upload_last_ms": round(up_last, 1),
        "upload_avg_ms": round(up_avg, 1),
        "upload_max_ms": round(up_max, 1),
        "upload_count": up_cnt,
        "upload_failures": up_fail,
        "upload_last_kb": up_last_kb,
        "upload_avg_kb": up_avg_kb,
        "perf_history": hist_recent,
        "cache_entries": c_entries,
        "cache_max_entries": CACHE_MAX_ENTRIES,
        "cache_mb": round(c_bytes / 1024 / 1024, 2),
        "cache_hits": c_hits,
        "cache_misses": c_misses,
        "uptime_s": uptime_s,
        "status": status,
    }
