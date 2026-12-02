import pytest
import sys
import os
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
_test_dir = tempfile.TemporaryDirectory(prefix="findurwayv3-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_test_dir.name) / 'tests.db').as_posix()}"
os.environ["ARBEITNOW_ENABLED"] = "false"
os.environ["ATS_BOARDS"] = ""
os.environ["SMARTRECRUITERS_COMPANIES"] = ""
os.environ["DEMO_MODE"] = "true"

from app.database import Base, engine, SessionLocal, init_db
from app.models.db_models import JobListing, SkillDemand  # noqa


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    db = SessionLocal()
    yield db
    db.rollback()
    db.close()
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


def pytest_sessionfinish(session, exitstatus):
    engine.dispose()
    _test_dir.cleanup()
