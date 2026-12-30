"""Hash chaining, tamper detection and database setup."""
from backend import db
from tests.support import IsolatedTestCase


class TestAuditTrail(IsolatedTestCase):
    def log(self, action):
        with db.db_session() as conn:
            db.log_audit_entry(conn, "tester", "Admin", action, "SYS", "01", "old", "new")

    def verify(self):
        with db.db_session() as conn:
            return db.verify_audit_chain(conn)

    def test_entries_link_to_the_previous_hash(self):
        self.log("FIRST")
        self.log("SECOND")
        rows = self.query("SELECT * FROM audit_trail ORDER BY id")
        self.assertEqual(rows[0]["prev_hash"], db.GENESIS_HASH)
        for previous, current in zip(rows, rows[1:]):
            self.assertEqual(current["prev_hash"], previous["entry_hash"])
        self.assertTrue(self.verify()["valid"])

    def test_tampering_is_detected(self):
        self.log("FIRST")
        self.log("SECOND")
        self.execute("UPDATE audit_trail SET new_value = 'forged' WHERE action = 'FIRST'")
        result = self.verify()
        self.assertFalse(result["valid"])
        self.assertEqual(result["first_invalid_id"], 2)

    def test_audit_entry_rolls_back_with_the_change(self):
        before = len(self.query("SELECT id FROM audit_trail"))
        with self.assertRaises(RuntimeError), db.db_session() as conn:
            db.log_audit_entry(conn, "tester", "Admin", "ABORTED", "SYS", "01", "a", "b")
            raise RuntimeError
        self.assertEqual(len(self.query("SELECT id FROM audit_trail")), before)


class TestDatabaseSetup(IsolatedTestCase):
    def test_registers_start_empty_and_stay_empty(self):
        db.init_db()
        self.assertEqual(len(self.query("SELECT id FROM controls")), 103)
        for table in ("risks", "audit_findings", "vendors", "dsar_requests"):
            self.assertEqual(self.query(f"SELECT * FROM {table}"), [])

    def test_sample_data_is_loaded_once_with_real_control_statuses(self):
        db.load_sample_data()
        db.load_sample_data()
        self.assertEqual(len(self.query("SELECT id FROM vendors")), 5)
        risks = {risk["id"]: risk for risk in self.query("SELECT * FROM risks")}
        self.assertEqual(len(risks), 8)
        self.assertEqual(self.control("A.5.30")["status"], "FAILED")
        self.assertEqual(risks["RSK-05"]["control_effectiveness"], 0.0)
