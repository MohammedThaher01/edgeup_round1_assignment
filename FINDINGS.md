# Findings

## What I found

Line numbers refer to the original starter files.

- **Blocking I/O (app.py:36–44; stub_llm.py:57–62):** The async route calls a synchronous client. Its sleep blocks the event loop, making concurrent customers wait in line.
- **Cross-user history (app.py:22–23, 38–44):** Every customer shares one conversation list. Bob's recap can reveal Alice's private message. Switching to async alone can also interleave turns and skip necessary tool calls.
- **Refund policy (tools.py:26–36; stub_llm.py:36–39):** The model always proposes INR 4,999. An INR 18,000 order can bypass approval; final-sale and nonexistent orders can be refunded; lower-value orders can be overpaid. Repeated requests can pay twice.
- **Tool validation and reporting (app.py:46–53; stub_llm.py:33–39, 47–52):** The model guesses ORD-1001 when no ID is given. Invalid tool calls can raise errors. The model claims a refund succeeded even when the tool rejects it, and normal tracking does not show actual status.
- **Infinite loop (app.py:41–56; stub_llm.py:50–51):** Tracking ORD-9999 repeatedly looks up the same order and may never return.
- **Weak test (test_agent.py:8–11):** Checking HTTP 200 and a string alone misses privacy, financial, correctness and performance defects.

## Before and after

Comparable reference runs were performed in the same AI-assisted test environment, Python 3.12.16, with the supplied dependency versions, unchanged loadtest.py and single-worker Uvicorn. Both used concurrency 20.

**Before (original code)**
```
concurrency      20
wall clock       10.14s
throughput       2.0 req/s
latency p50      5.32s
latency p95      9.60s
HTTP 200         20/20
```

**After (final fixed code)**
```
concurrency      20
wall clock       0.56s
throughput       35.8 req/s
latency p50      0.53s
latency p95      0.53s
HTTP 200         20/20
```

**My own local run after modifying the code**
```
concurrency      20
wall clock       0.52s
throughput       38.3 req/s
latency p50      0.26s
latency p95      0.28s
HTTP 200         20/20
```

The local result was recorded during development; the exact final revision was not independently verified for this run. Its roughly 0.25s median may reflect requests completing in one model call, whereas the final service deliberately makes two calls for normal tracking. I would rerun the final archive locally before comparing these figures. The comparable reference runs demonstrate ~17.9x throughput and a p95 reduction from 9.60s to 0.53s.

## What I changed and why

- Await the provided AsyncLLM so requests overlap. Cap the loop at six calls, time out slow calls and stop repeated actions.
- Store separate histories by user ID, serialize same-user requests with asyncio locks, and retain the latest 20 complete turns.
- Validate tool names, argument types and explicit order IDs; return actual order status and authoritative refund outcomes.
- Check order existence, final-sale status, positive amount and approval threshold before logging any refund. Interpret this demo as full-order refunds, using the order's actual price. Make duplicate checks atomic within the process.
- Add 22 regression cases covering isolation, concurrency, refund logs, invalid tool calls and bounded execution. All passed in the reference environment; seven selected cases failed against the unchanged starter, whose original test passed. AI assistance was used to implement and validate the fixes.

## What I would do with another week

- Authenticate users and enforce order ownership; the supplied order book has no ownership metadata. Add explicit refund confirmation and a real human-approval workflow.
- Persist history and refunds, adding database transactions and unique idempotency keys across workers. Current state and locks are process-local.
- Add session expiration, global concurrency limits, metrics and mixed-workload load tests, including provider failures. Define partial-refund semantics explicitly.
