import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import scheduler
from app.models import Base, ScheduledSync
from app.scheduler import TIMEZONE, claim_slot, latest_slot, run_update


def paris(day: int, hour: int, minute: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=TIMEZONE).astimezone(
        timezone.utc
    )


class SlotTests(unittest.TestCase):
    def test_slot_starts_on_tuesday_at_nine_in_paris(self):
        self.assertEqual(latest_slot(paris(1, 8, 59)).isoformat(), "2026-11-24")
        self.assertEqual(latest_slot(paris(1, 9)).isoformat(), "2026-12-01")
        self.assertEqual(latest_slot(paris(7, 23)).isoformat(), "2026-12-01")
        # Summer time
        self.assertEqual(latest_slot(paris(4, 8, 59, 8)).isoformat(), "2026-07-28")
        self.assertEqual(latest_slot(paris(4, 9, 0, 8)).isoformat(), "2026-08-04")


class ClaimTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.addCleanup(self.session.close)

    def finish(self, slot: str, status: str, when: datetime):
        row = self.session.get(ScheduledSync, slot)
        row.status = status
        row.updated_at = when
        self.session.commit()

    def test_first_start_waits_then_each_week_runs_once(self):
        self.assertIsNone(claim_slot(self.session, paris(25, 21, month=11)))
        self.assertIsNone(claim_slot(self.session, paris(1, 8)))
        self.assertEqual(claim_slot(self.session, paris(1, 9)), "2026-12-01")
        self.finish("2026-12-01", "completed", paris(1, 10))
        self.assertIsNone(claim_slot(self.session, paris(3, 12)))
        # Computer off on Tuesday: caught up on Thursday.
        self.assertEqual(claim_slot(self.session, paris(10, 18)), "2026-12-08")

    def test_failure_is_retried_after_an_hour_three_times_at_most(self):
        claim_slot(self.session, paris(25, 21, month=11))
        now = paris(1, 9)
        for _ in range(3):
            self.assertEqual(claim_slot(self.session, now), "2026-12-01")
            self.finish("2026-12-01", "failed", now)
            self.assertIsNone(claim_slot(self.session, now + timedelta(minutes=59)))
            now += timedelta(hours=1)
        self.assertIsNone(claim_slot(self.session, now))


class UpdateTests(unittest.IsolatedAsyncioTestCase):
    async def test_runs_in_order_and_stops_on_failure(self):
        calls = []

        def step(name, status):
            async def start(season, league):
                calls.append((name, season, league))
                return {"job_id": name, "status": status, "error": "boom"}

            return start, {}

        steps = (step("a", "completed"), step("b", "failed"), step("c", "completed"))
        with patch.object(scheduler, "STEPS", steps):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                await run_update()
        self.assertEqual([call[0] for call in calls], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
