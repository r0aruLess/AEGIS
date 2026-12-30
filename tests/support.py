"""Shared test fixtures. Tests never touch the real database or evidence folder."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import db
from checks import evidence_collector


class IsolatedTestCase(unittest.TestCase):
    """Gives each test its own temporary database and evidence folder."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp_dir = Path(temp.name)
        self.evidence_dir = self.temp_dir / "evidence"
        for target, name, value in (
            (db, "DB_PATH", self.temp_dir / "test.db"),
            (evidence_collector, "EVIDENCE_DIR", self.evidence_dir),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        db.init_db()

    def query(self, sql, params=()):
        with db.db_session() as conn:
            return [dict(row) for row in conn.execute(sql, params)]

    def execute(self, sql, params=()):
        with db.db_session() as conn:
            conn.execute(sql, params)

    def control(self, control_id):
        return self.query("SELECT * FROM controls WHERE id = ?", (control_id,))[0]
