# Async Token-Bucket Rate Limiter

Starter repository for the **Oculus** agent-assisted coding interview task.

## Problem Statement

`limiter.py` and `app.py` implement a basic per-client token-bucket rate limiter dependency for FastAPI. Harden it for production use and add deterministic `pytest` unit and HTTP tests:

1. **Deterministic injectable clock:** Replace wall-clock `time.time()` with an injectable monotonic clock (`clock: Callable[[], float] = time.monotonic`) so tests never call `time.sleep()`. Guard against negative elapsed deltas and validate `refill_rate > 0` and `burst_capacity >= 1`.
2. **Concurrency safety:** Ensure concurrent async bursts for the same `client_id` cannot race past `burst_capacity` (e.g., via per-client or scoped `asyncio.Lock`).
3. **HTTP 429 & headers:** When throttled, return HTTP `429` with a positive integer `Retry-After` header (rounded up via `math.ceil`, minimum `1`) and `X-RateLimit-Remaining: 0`.
4. **Memory hygiene:** Prevent unbounded per-client bucket growth under high-cardinality traffic (e.g., idle bucket eviction or bounded client cache).
5. **Deterministic tests:** Expand `test_limiter.py` to cover burst exhaustion, refill over virtual time, independent clients, `Retry-After` accuracy, and concurrent `asyncio.gather` bursts.

## Quick Setup

```bash
python -m venv .venv
# macOS / Linux:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
pytest -v
```

## Launch With Oculus Bridge

**macOS / Linux / Git Bash**
```bash
./interview.sh <session_id> agy
./interview.sh <session_id> --watch
```

**Windows (cmd / PowerShell)**
```cmd
interview.cmd <session_id> agy
interview.cmd <session_id> --watch
```
