"""Failing test for Fix 2: background worker that runs due schedules from the min-heap."""

from __future__ import annotations

import time
from pathlib import Path

from orvik.services.platform import OrvikPlatform


def test_run_due_schedules_pops_heap_dispatches_and_reschedules(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "sched.db")
    try:
        now = time.time()
        sched = plat.add_schedule(
            name="Due Task",
            seed_url="https://example.com",
            interval_seconds=60,
            priority=1,
            mode="bfs",
            missed_policy="run_once",
        )
        # Force schedule to be due in the past
        sched["next_run_ts"] = now - 5.0
        plat.repo.upsert("schedules", sched)
        plat.schedules.set(sched["id"], sched)
        plat.schedule_heap.clear()
        plat.schedule_heap.push((sched["next_run_ts"], sched["priority"], sched["id"]))

        dispatched = plat.run_due_schedules(now_ts=now)
        assert len(dispatched) == 1
        assert dispatched[0]["seed_url"] == "https://example.com"

        updated = plat.schedules.get(sched["id"])
        assert updated is not None
        assert updated["last_run_ts"] == now
        assert updated["next_run_ts"] > now
    finally:
        plat.close()


def test_scheduler_missed_policy_skip_advances_without_running(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "sched_skip.db")
    try:
        now = time.time()
        sched = plat.add_schedule(
            name="Missed Skip Task",
            seed_url="https://example.com",
            interval_seconds=60,
            priority=2,
            missed_policy="skip",
        )
        # Missed by more than one full interval
        sched["next_run_ts"] = now - 300.0
        plat.repo.upsert("schedules", sched)
        plat.schedules.set(sched["id"], sched)
        plat.schedule_heap.clear()
        plat.schedule_heap.push((sched["next_run_ts"], sched["priority"], sched["id"]))

        dispatched = plat.run_due_schedules(now_ts=now)
        assert dispatched == []
        updated = plat.schedules.get(sched["id"])
        assert updated is not None
        assert updated["next_run_ts"] > now
    finally:
        plat.close()
