"""Evidence collection, control updates and the repository and infrastructure checks."""
import json

from backend import db
from checks.evidence_collector import load_evidence_artifacts, save_evidence_artifact
from checks.github_check import CONTROLS as GITHUB_CONTROLS, run_github_security_check, scan_for_secrets
from checks.infrastructure_check import CONTROLS as INFRA_CONTROLS, audit_backup_posture, run_infrastructure_security_check
from tests.support import IsolatedTestCase


class TestEvidence(IsolatedTestCase):
    def save(self, check_id="TEST_CHECK", **results):
        controls = {key.replace("_", "."): value for key, value in results.items()}
        return save_evidence_artifact(check_id, "PASSED", "Summary", {"metric": 1}, "Test Runner", controls)

    def test_artifact_is_saved_and_verified(self):
        artifact = self.save()
        saved = json.loads((self.evidence_dir / f"{artifact['artifact_id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["sha256_fingerprint"], artifact["sha256_hash"])
        self.assertTrue(load_evidence_artifacts()[0]["integrity_verified"])

    def test_tampered_artifact_is_flagged(self):
        artifact = self.save()
        path = self.evidence_dir / f"{artifact['artifact_id']}.json"
        path.write_text(path.read_text(encoding="utf-8").replace('"metric": 1', '"metric": 2'), encoding="utf-8")
        self.assertFalse(load_evidence_artifacts()[0]["integrity_verified"])

    def test_rapid_runs_do_not_overwrite_each_other(self):
        self.assertEqual(len({self.save()["artifact_id"] for _ in range(5)}), 5)
        self.assertEqual(len(load_evidence_artifacts()), 5)

    def test_worst_verdict_wins_across_checks(self):
        self.save("CHECK_A", A_8_24="WARNING")
        self.save("CHECK_B", A_8_24="PASSED")
        self.assertEqual(self.control("A.8.24")["status"], "WARNING")
        self.save("CHECK_A", A_8_24="PASSED")
        self.assertEqual(self.control("A.8.24")["status"], "PASSED")

    def test_exempt_controls_are_left_alone(self):
        self.execute("UPDATE controls SET status = 'EXEMPT' WHERE id = 'A.8.24'")
        self.save(A_8_24="FAILED")
        self.assertEqual(self.control("A.8.24")["status"], "EXEMPT")

    def test_notes_keep_one_entry_per_check(self):
        legacy = " [AUTOMATED AUDIT]: Scanned by Aegis GRC. SHA256 Evidence: abc123... Findings: 0"
        self.execute("UPDATE controls SET notes = ? WHERE id = 'A.8.24'", ("Written by a person." + legacy * 3,))
        self.save(A_8_24="PASSED")
        self.save(A_8_24="PASSED")
        notes = self.control("A.8.24")["notes"]
        self.assertTrue(notes.startswith("Written by a person."))
        self.assertNotIn("AUTOMATED AUDIT", notes)
        self.assertEqual(notes.count("[TEST_CHECK]"), 1)

    def test_audit_entry_records_the_real_prior_status(self):
        self.execute("UPDATE controls SET status = 'FAILED' WHERE id = 'A.8.24'")
        self.save(A_8_24="PASSED")
        entry = self.query("SELECT * FROM audit_trail ORDER BY id DESC LIMIT 1")[0]
        self.assertEqual((entry["prior_value"], entry["new_value"]), ("FAILED", "PASSED"))

    def test_linked_risks_are_rescored(self):
        with db.db_session() as conn:
            db.insert_risk(conn, risk_id="R1", title="t", category="c", likelihood=4, impact=5,
                           control_id="A.8.24", treatment="Mitigate", owner="o", status="Active")
        self.save(A_8_24="FAILED")
        self.assertEqual(self.query("SELECT residual_score FROM risks")[0]["residual_score"], 20)


class TestRepositoryCheck(IsolatedTestCase):
    def test_finds_secrets(self):
        (self.temp_dir / "leak.txt").write_text("AKIA" + "A" * 16, encoding="utf-8")
        self.assertEqual([f["secret_type"] for f in scan_for_secrets(self.temp_dir)], ["AWS Access Key"])

    def test_leaked_secret_fails_only_the_controls_it_concerns(self):
        (self.temp_dir / "leak.txt").write_text("AKIA" + "A" * 16, encoding="utf-8")
        self.assertEqual(run_github_security_check(self.temp_dir)["status"], "WARNING")
        self.assertEqual(self.control("A.8.28")["status"], "WARNING")

    def test_this_repository_is_clean(self):
        self.assertEqual(run_github_security_check()["status"], "PASSED")

    def test_declared_controls_match_results(self):
        run_github_security_check()
        run_infrastructure_security_check()
        for artifact in load_evidence_artifacts():
            declared = GITHUB_CONTROLS if artifact["check_id"].startswith("GITHUB") else INFRA_CONTROLS
            self.assertEqual(set(artifact["telemetry"]["control_results"]), set(declared))


class TestInfrastructureCheck(IsolatedTestCase):
    def test_missing_backup_is_not_reported_as_verified(self):
        self.assertEqual(run_infrastructure_security_check()["status"], "WARNING")
        self.assertEqual(self.control("A.8.13")["status"], "WARNING")

    def test_recent_backup_passes(self):
        (self.temp_dir / "backups").mkdir()
        (self.temp_dir / "backups" / "copy.db").touch()
        self.assertEqual(audit_backup_posture()["status"], "PASSED")

    def test_broken_audit_chain_fails_logging_control(self):
        self.execute("UPDATE audit_trail SET new_value = 'forged' WHERE id = 1")
        run_infrastructure_security_check()
        self.assertEqual(self.control("A.8.15")["status"], "FAILED")
