import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.cache import cached_by_session
from app.models import Base, Team


class CacheTests(unittest.TestCase):
    def test_result_is_reused_until_a_commit_changes_data(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        calls = []

        @cached_by_session
        def load(session, key):
            calls.append(key)
            return len(calls)

        with Session(engine) as session:
            self.assertEqual(load(session, "a"), 1)
            session.commit()
            self.assertEqual(load(session, "a"), 1)
            session.add(Team(id="team-1", name="Team One"))
            session.commit()
            self.assertEqual(load(session, "a"), 2)


if __name__ == "__main__":
    unittest.main()
