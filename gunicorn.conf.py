"""v4.2.5 audit Concurrency #3 — gunicorn config.

Mounts gevent's `monkey.patch_all()` BEFORE any other import so every
`threading.Lock`, `socket`, `time.sleep`, `ssl`, `select`, `subprocess`
in the codebase is gevent-cooperative. The systemd unit's
`-k gevent` flag patches the worker class but not stdlib globally;
historically older gevent versions left `threading.Semaphore` un-patched,
which would cause our `_LLM_GATE` to block the entire greenlet hub
instead of only the calling greenlet.

This file is auto-loaded by gunicorn when it lives at the repo root and
gunicorn is invoked from there. For systemd we already `WorkingDirectory=`
the repo, so this picks up automatically.
"""
import gevent.monkey

gevent.monkey.patch_all()


# Refuse to boot with >1 worker. ~10 module-level caches (last-turn stats,
# rate-limit buckets, _CONCURRENT_STREAMS, the Chroma client + embedder
# singletons, library caches), the single _LLM_GATE, and the in-memory rate
# limiter are coherent ONLY under one worker. A deployer who sets --workers 2
# to "use the Pi's cores" would silently diverge caches, double every rate
# limit, and 2× the ~400MB embedder → near-certain OOM on the 8GB Pi. Fail loud.
def on_starting(server):
    n = getattr(server.cfg, "workers", 1)
    if n != 1:
        raise RuntimeError(
            f"OKAE requires workers=1 (got {n}). Single-worker is load-bearing: "
            "module caches, the LLM gate, and the rate limiter all assume it. "
            "Refusing to start."
        )


# v4.2.5 audit Deploy#7 — health smoke check at gunicorn boot. Logged
# to stderr (→ journald) so the deployer can see in `journalctl` whether
# the worker successfully imported `app.main`.
def post_fork(server, worker):
    server.log.info(f"OKAE worker {worker.pid} ready (gevent monkey-patched)")


# Single worker keeps in-process LRU caches valid. SSE concurrency is
# served by gevent greenlets — NOT OS threads. Mirrors systemd ExecStart.
#
# v4.2.5 round-20 audit R20#6 LOW — `threads = 16` was a leftover from
# the `gthread` worker we briefly ran in v4.1 and is silently ignored
# under `worker_class = "gevent"`: gevent uses greenlets multiplexed on
# a single OS thread, so the setting did nothing — but it MISLED a
# reader trying to reason about where backpressure comes from. Dropped
# entirely. Greenlet concurrency is bounded by `worker_connections`
# (gunicorn default 1000) and the per-resource gates (`_LLM_GATE`,
# `_VOICE_GATE`, `_CONCURRENT_STREAMS`).
workers = 1
worker_class = "gevent"
worker_connections = 1000
timeout = 600
# Give in-flight SSE turns up to 2 min to finish on a `systemctl restart`
# (default is 30s, which SIGKILLs a student mid-answer). Bounded so a wedged
# worker still dies in reasonable time.
graceful_timeout = 120
bind = "0.0.0.0:3000"
