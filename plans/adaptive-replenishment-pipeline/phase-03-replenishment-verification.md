# Phase 03: Circuit Breakers & Replenishment Unit Tests

**Objective:** Write comprehensive unit and integration tests to verify the dynamic replenishment loop, source exhaustion handling, and circuit breaker tripping.

## Tasks
1. Create `tests/unit/test_replenishment_runner.py`:
   - Test 1: **Normal Replenishment**: Mock 5 failures in Batch 1; runner triggers Batch 2 and achieves exact target count (e.g. target=5, batch1 has 2 clean, batch2 has 3 clean -> total 5 clean, stops).
   - Test 2: **Circuit Breaker**: Mock 15 consecutive article failures; runner trips breaker and marks job `FAILED`.
   - Test 3: **Source Exhaustion**: OpenAlex returns 0 further results before reaching target; runner stops cleanly with `COMPLETED` and partial clean count.
2. Run pytest suite `pytest tests/` and verify zero regressions.

## Acceptance Criteria
- All tests in `tests/unit/test_replenishment_runner.py` pass.
- Full test suite passes without breaking existing pipeline tests.
