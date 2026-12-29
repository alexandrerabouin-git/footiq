"""Quand relancer dbt : nouvelles données, synchro terminée, pas de lancement en cours."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from app import transform

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


class FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


@contextmanager
def state(latest, built, syncing=False):
    session = mock.MagicMock()
    session.__enter__.return_value = session
    with mock.patch.object(transform, "get_session_factory", return_value=lambda: session), \
         mock.patch.object(transform, "get_database_url"), \
         mock.patch.object(transform, "_latest_data", return_value=latest), \
         mock.patch.object(transform, "_last_built", return_value=built), \
         mock.patch.object(transform, "_sync_running", return_value=syncing), \
         mock.patch.object(transform, "datetime", FixedDateTime):
        yield


class NeedsBuildTests(unittest.TestCase):
    def test_first_run_builds_the_tables(self):
        with state(latest=NOW - timedelta(hours=1), built=None):
            self.assertTrue(transform.needs_build())

    def test_new_data_since_last_build(self):
        with state(latest=NOW - timedelta(hours=1), built=NOW - timedelta(days=7)):
            self.assertTrue(transform.needs_build())

    def test_nothing_new(self):
        with state(latest=NOW - timedelta(days=7), built=NOW - timedelta(days=7)):
            self.assertFalse(transform.needs_build())

    def test_waits_while_data_is_still_arriving(self):
        with state(latest=NOW - timedelta(seconds=30), built=None):
            self.assertFalse(transform.needs_build())

    def test_waits_for_the_sync_to_finish(self):
        with state(latest=NOW - timedelta(hours=1), built=None, syncing=True):
            self.assertFalse(transform.needs_build())

    def test_no_data_at_all(self):
        with state(latest=None, built=None):
            self.assertFalse(transform.needs_build())


if __name__ == "__main__":
    unittest.main()
