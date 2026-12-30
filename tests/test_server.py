"""HTTP API behaviour, against a real server on a free port."""
import datetime
import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from unittest import mock

from backend import db
from backend.server import AegisRequestHandler
from tests.support import IsolatedTestCase


class TestServer(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(AegisRequestHandler, "log_message")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), AegisRequestHandler)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, role="Admin", content_type="application/json"):
        headers = {"X-User-Name": "tester", "Content-Type": content_type}
        if role:
            headers["X-User-Role"] = role
        payload = body if isinstance(body, (str, type(None))) else json.dumps(body)
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        try:
            conn.request(method, path, payload, headers)
            response = conn.getresponse()
            content = response.read()
            is_json = response.getheader("Content-Type").startswith("application/json")
            return response.status, json.loads(content) if is_json else content
        finally:
            conn.close()

    # Static files

    def test_dashboard_is_served(self):
        for path in ("/", "/app.js", "/dashboard/", "/dashboard/styles.css", "/assets/home.svg",
                     "/dashboard/assets/home.svg", "/controls/iso27001_2022.json",
                     "/data/real_vulnerabilities_dataset.csv"):
            self.assertEqual(self.request("GET", path)[0], 200, path)

    def test_private_files_are_not_served(self):
        for path in ("/backend/aegis_grc.db", "/backend/server.py", "/.git/config", "/.gitignore", "/pyproject.toml",
                     "/dashboard/README.md", "/assets/../README.md", "/assets/..%2f..%2fpyproject.toml",
                     "/controls/../ml_engine/model_evaluation_report.json",
                     "/controls/..%2fml_engine%2fmodel_evaluation_report.json"):
            self.assertEqual(self.request("GET", path)[0], 404, path)

    # Permissions and bad requests

    def test_only_write_roles_can_change_data(self):
        for role in ("Auditor", "Unknown", None):
            status, _ = self.request("PUT", "/api/controls/A.5.1", {"status": "FAILED"}, role=role)
            self.assertEqual(status, 403)
        self.assertEqual(self.control("A.5.1")["status"], "PASSED")

    def test_bad_requests_get_clear_errors(self):
        self.assertEqual(self.request("POST", "/api/risks", "{oops")[0], 400)
        self.assertEqual(self.request("POST", "/api/risks", "[]")[0], 400)
        self.assertEqual(self.request("POST", "/api/risks", "{}", content_type="text/plain")[0], 415)
        self.assertEqual(self.request("PUT", "/api/controls/A.5.1", {"status": "GREAT"})[0], 400)
        self.assertEqual(self.request("PUT", "/api/controls/NOPE", {"status": "PASSED"})[0], 404)
        self.assertEqual(self.request("PUT", "/api/findings/NOPE", {"status": "Open"})[0], 404)

    # Records

    def test_risk_uses_the_controls_actual_status(self):
        risk = {"title": "Outage", "inherent_likelihood": 4, "inherent_impact": 5, "control_id": "A.5.30"}
        self.assertEqual(self.request("POST", "/api/risks", risk)[0], 201)
        self.assertEqual(self.request("GET", "/api/risks")[1][0]["residual_score"], 20)  # A.5.30 is FAILED

        self.request("PUT", "/api/controls/A.5.30", {"status": "PASSED"})
        self.assertEqual(self.request("GET", "/api/risks")[1][0]["residual_score"], 6)

    def test_invalid_risks_are_rejected(self):
        valid = {"title": "t", "inherent_likelihood": 3, "inherent_impact": 3, "control_id": "A.5.1"}
        for change in ({"inherent_impact": 9}, {"title": ""}, {"control_id": "A.99"}, {"treatment": "Ignore"}):
            self.assertEqual(self.request("POST", "/api/risks", {**valid, **change})[0], 400, change)

    def test_dsar_due_date_follows_submission_date(self):
        body = {"subject_name": "Test Person", "submission_date": "2026-01-15"}
        self.assertEqual(self.request("POST", "/api/privacy/dsar", body)[0], 201)
        self.request("POST", "/api/privacy/dsar", {"subject_name": "Test Person"})
        latest, older = self.request("GET", "/api/privacy/dsar")[1]
        self.assertEqual(older["due_date"], "2026-02-14")
        self.assertEqual(latest["submission_date"], datetime.date.today().isoformat())

    def test_soa_exclusion_persists_and_partial_updates_keep_it(self):
        self.request("PUT", "/api/soa/A.7.1", {"soa_included": False, "soa_justification": "No offices"})
        self.request("PUT", "/api/soa/A.7.1", {"soa_justification": "Fully remote"})
        control = self.control("A.7.1")
        self.assertEqual((control["soa_included"], control["soa_justification"]), (0, "Fully remote"))

    def test_finding_update_logs_the_previous_status(self):
        db.load_sample_data()
        self.request("PUT", "/api/findings/mNC-01", {"status": "Remediated & Closed"})
        entry = self.query("SELECT * FROM audit_trail ORDER BY id DESC LIMIT 1")[0]
        self.assertEqual((entry["user"], entry["prior_value"]), ("tester", "Open"))

    # Checks, simulation and analysis

    def test_control_check_runs_only_relevant_checks(self):
        _, data = self.request("POST", "/api/checks/run", {"control_id": "A.8.20"})
        self.assertEqual([r["check_id"] for r in data["results"]], ["TERRAFORM_IAC_AUDIT"])
        self.assertEqual(self.request("POST", "/api/checks/run", {"control_id": "A.7.1"})[0], 400)

    def test_fair_simulation_uses_its_parameters(self):
        self.assertEqual(self.request("GET", "/api/fair-simulation?tef=2&strength=100")[1]["mean_ale"], 0)
        self.assertEqual(self.request("GET", "/api/fair-simulation?strength=500")[0], 400)
        self.assertEqual(self.request("GET", "/api/fair-simulation?tef=nan")[0], 400)

    def test_concurrent_writes_keep_the_audit_chain_intact(self):
        threads = [
            threading.Thread(target=self.request, args=("PUT", f"/api/controls/A.5.{n}", {"notes": "edited"}))
            for n in range(1, 13)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        with db.db_session() as conn:
            result = db.verify_audit_chain(conn)
        self.assertEqual((result["valid"], result["entries_checked"]), (True, 13))
