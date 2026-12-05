# Phase 06B — Gateway reliability and performance verification

**Status:** Local transport, provider adapter, quota/recovery and bounded synthetic-load checks completed. No gateway runtime change was needed or made in this checkpoint.

## Focused checks

- Gateway transport/runtime and provider adapters: **49 passed** (`test_gateway_transport.py`, `test_gateway_runtime.py`, `test_provider_adapters.py`). These use controlled/mock upstream behavior, not live providers.
- PostgreSQL gateway, M18 quota and Phase 04 grant checks: **13 passed** against two separate databases in the disposable local PostgreSQL 16/pgvector container.
- Gateway request behavior in the focused suite covers provider failures, 429 handling, timeouts, disconnect cancellation, bounded failover, quota reservation/accounting, and duplicate/cache behavior. The full backend regression is reported in the final integration checkpoint.

## Bounded synthetic load

The test-only FastAPI browser application was served on loopback with synthetic fixtures and external inference disabled. A 15-second Locust run used at most **8 simulated users** and recorded **286 requests**, **0 failures**, and **18.87 requests/second**. Aggregate latency was **p50 3 ms, p95 11 ms, p99 17 ms, maximum 58 ms**. The workload mixed health/readiness, synthetic order reads, support queue and policy reads, workspace reads, and conversation/message/handoff/refund-rejection mutations.

This is an in-memory SQLite browser-test app load probe, not a PostgreSQL gateway capacity test. It cannot establish production capacity or model-provider performance. CPU/RAM, connection-pool occupancy, provider saturation, queue depth, long-duration soak, and recovery-time measurements were not collected.

## Separate historical gateway benchmark

The Phase 04 controlled fake-provider/PostgreSQL benchmark remains a distinct measurement: 12 concurrent requests had p50 **1,740.91 ms**, p95/p99 **2,300.37 ms**, and **5.21 requests/second**. A 12-request duplicate batch had p50 **275.43 ms**, p95/p99 **289.06 ms**, and **41.15 requests/second**; 11 duplicate upstream requests were saved and 12 of 28 cache lookups were hits/shared. A simulated 429 failover succeeded once. Quota SQL statement count decreased from 172 to 148 (~14%), but quota SQL elapsed time and request tail latency did not measurably improve. These short sequential samples do not justify a scalability claim.

## Limitations

- No live inference, provider credentials, hosted database, cloud service, or production traffic was used.
- The small Locust probe and the historical controlled benchmark are not directly comparable: different app/database/upstream setup and workload. The historical benchmark is retained without rerunning or relabeling it.
- No feature change is proposed from these measurements; shared quota locking remains necessary for budget correctness.
