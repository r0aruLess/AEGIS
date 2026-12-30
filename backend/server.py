"""
Aegis GRC - REST API and Dashboard Server

Python standard library only, except spreadsheet analysis, which needs the ML
dependencies in pyproject.toml.

The role header is a demo persona switch, not authentication. The server therefore
listens on localhost only and must not be exposed to a network.
"""
import datetime
import json
import re
import secrets
import sys
import urllib.parse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:  # Allows `python backend/server.py`
    sys.path.insert(0, str(REPO_ROOT))

from backend.db import (
    db_session, init_db, insert_risk, insert_row, load_controls_file, log_audit_entry, refresh_linked_risks, utc_now,
)
from backend.fair_engine import run_fair_monte_carlo
from backend.risk import CONTROL_STATUSES, TREATMENTS
from checks import github_check, infrastructure_check, terraform_check
from checks.evidence_collector import load_evidence_artifacts

HOST = "127.0.0.1"
PORT = 8000

READ_ONLY_ROLE = "Auditor"
WRITE_ROLES = ("Admin", "Control Owner")
MAX_BODY_BYTES = 10 * 1024 * 1024
DSAR_SLA_DAYS = 30
FINDING_STATUSES = ("Open", "In Progress", "Under Review", "Remediated & Closed")

# Only these folders and file types are served. The database and source code are not.
STATIC_FOLDERS = {
    "dashboard": {".html": "text/html", ".js": "application/javascript", ".css": "text/css"},
    "dashboard/assets": {".svg": "image/svg+xml"},
    "controls": {".json": "application/json"},
    "data": {".csv": "text/csv"},
}

CHECKS = {
    "github": (github_check.CONTROLS, github_check.run_github_security_check),
    "infra": (infrastructure_check.CONTROLS, infrastructure_check.run_infrastructure_security_check),
    "terraform": (terraform_check.CONTROLS, terraform_check.run_terraform_compliance_check),
}


class ApiError(Exception):
    """An error to report to the client as JSON."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# --- Input validation --------------------------------------------------------

def require_text(body: dict, field: str, default: str | None = None) -> str:
    value = body.get(field, default)
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, f"'{field}' is required")
    return value.strip()


def require_choice(body: dict, field: str, choices, default: str | None = None) -> str:
    value = require_text(body, field, default)
    if value not in choices:
        raise ApiError(400, f"'{field}' must be one of: {', '.join(choices)}")
    return value


def require_scale(body: dict, field: str) -> int:
    try:
        value = int(body.get(field))
    except (TypeError, ValueError):
        value = 0
    if not 1 <= value <= 5:
        raise ApiError(400, f"'{field}' must be a whole number from 1 to 5")
    return value


def query_number(query: dict, field: str, default: float) -> float:
    try:
        return float(query.get(field, default))
    except ValueError:
        raise ApiError(400, f"'{field}' must be a number") from None


# --- GET endpoints -----------------------------------------------------------

def fetch_all(sql: str) -> list:
    with db_session() as conn:
        return [dict(row) for row in conn.execute(sql)]


@lru_cache(maxsize=1)
def framework_mappings() -> dict:
    return {control["id"]: control.get("mappings", {}) for control in load_controls_file("iso27001_2022.json")}


def get_health(query):
    return {
        "status": "healthy",
        "system": "Aegis GRC Operations Engine",
        "version": "2.4.0",
        "frameworks": ["ISO/IEC 27001:2022", "ISO/IEC 27701:2025", "ISO/IEC 42001:2023"],
    }


def get_controls(query):
    controls = fetch_all("SELECT * FROM controls ORDER BY id")
    for control in controls:
        control["properties"] = json.loads(control["properties"] or "[]")
        control["concepts"] = json.loads(control["concepts"] or "[]")
        control["mappings"] = framework_mappings().get(control["id"], {})
    return controls


def get_fair_simulation(query):
    """Scale the default estimate ranges around the requested most-likely values."""
    tef = query_number(query, "tef", 12.0)
    loss = query_number(query, "loss", 120_000.0)
    strength_pct = query_number(query, "strength", 75.0)
    if not 0 <= tef <= 100:
        raise ApiError(400, "'tef' must be from 0 to 100 events per year")
    if not 0 <= loss <= 1e12:
        raise ApiError(400, "'loss' must be from 0 to 1 trillion")
    if not 0 <= strength_pct <= 100:
        raise ApiError(400, "'strength' must be from 0 to 100")
    return run_fair_monte_carlo(
        tef_low=tef * 2 / 12, tef_likely=tef, tef_high=tef * 35 / 12,
        control_strength=strength_pct / 100,
        loss_low=loss * 25 / 120, loss_likely=loss, loss_high=loss * 750 / 120,
    )


def get_ml_metrics(query):
    path = REPO_ROOT / "ml_engine" / "model_evaluation_report.json"
    if not path.exists():
        raise ApiError(404, "Model has not been evaluated. Run: uv run python -m ml_engine.train_model")
    return json.loads(path.read_text(encoding="utf-8"))


def get_ai_governance(query):
    reference = load_controls_file("iso42001_ai.json")
    return {
        "systems": fetch_all("SELECT * FROM ai_systems"),
        "tiers": reference.get("eu_ai_act_tiers", []),
        "controls": reference.get("controls_42001", []),
    }


def table_endpoint(sql: str):
    return lambda query: fetch_all(sql)


GET_ROUTES = {
    "/api/health": get_health,
    "/api/controls": get_controls,
    "/api/soa": table_endpoint(
        "SELECT id, framework, theme, title, soa_included, soa_justification, status, owner FROM controls ORDER BY id"
    ),
    "/api/risks": table_endpoint("SELECT * FROM risks ORDER BY inherent_score DESC"),
    "/api/audit-trail": table_endpoint("SELECT * FROM audit_trail ORDER BY id DESC LIMIT 50"),
    "/api/privacy/ropa": table_endpoint("SELECT * FROM ropa_activities"),
    "/api/privacy/dsar": table_endpoint("SELECT * FROM dsar_requests ORDER BY submission_date DESC"),
    "/api/vendors": table_endpoint("SELECT * FROM vendors ORDER BY sig_score DESC"),
    "/api/findings": table_endpoint("SELECT * FROM audit_findings ORDER BY due_date"),
    "/api/fair-simulation": get_fair_simulation,
    "/api/oscal": lambda query: load_controls_file("oscal_catalog.json"),
    "/api/ml-metrics": get_ml_metrics,
    "/api/ai-governance": get_ai_governance,
    "/api/evidence": lambda query: load_evidence_artifacts(),
}


# --- POST endpoints ----------------------------------------------------------

def run_checks(body, user, role):
    """Run every check, one named check, or the checks that test one control."""
    control_id = body.get("control_id")
    target = body.get("target", "all")
    if control_id:
        selected = [run for controls, run in CHECKS.values() if control_id in controls]
        if not selected:
            raise ApiError(400, f"No automated check covers {control_id}. Assess it manually.")
    elif target == "all":
        selected = [run for _, run in CHECKS.values()]
    elif target in CHECKS:
        selected = [CHECKS[target][1]]
    else:
        raise ApiError(400, f"'target' must be one of: all, {', '.join(CHECKS)}")
    return 200, {"status": "COMPLETED", "triggered_by": user, "results": [run() for run in selected]}


def analyze_spreadsheet(body, user, role):
    rows = body.get("rows")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ApiError(400, "'rows' must be a list of objects")
    try:  # Imported here so the rest of the server runs without the ML dependencies.
        from analyzer.assess_spreadsheet import assess_rows
        from ml_engine.train_model import get_trained_classifier
    except ImportError:
        raise ApiError(503, "Spreadsheet analysis needs the ML dependencies. Run: uv sync") from None
    results = assess_rows(rows, get_trained_classifier())
    return 200, {"total": len(results), "skipped": len(rows) - len(results), "results": results}


def create_risk(body, user, role):
    risk_id = f"RSK-{secrets.token_hex(4).upper()}"
    fields = {
        "title": require_text(body, "title"),
        "category": require_text(body, "category", "General Security"),
        "likelihood": require_scale(body, "inherent_likelihood"),
        "impact": require_scale(body, "inherent_impact"),
        "control_id": require_text(body, "control_id"),
        "treatment": require_choice(body, "treatment", TREATMENTS, "Mitigate"),
        "owner": require_text(body, "owner", user),
    }
    with db_session() as conn:
        try:
            score = insert_risk(conn, risk_id=risk_id, status="Active", **fields)
        except ValueError as error:
            raise ApiError(400, str(error)) from None
        log_audit_entry(conn, user, role, "CREATE_RISK", "RISK", risk_id, "NONE",
                        f"Inherent:{score.inherent_score}->Residual:{score.residual_score}")
    return 201, {"success": True, "risk_id": risk_id}


def create_dsar(body, user, role):
    today = datetime.date.today()
    try:
        submitted = datetime.date.fromisoformat(body.get("submission_date") or today.isoformat())
    except (TypeError, ValueError):
        raise ApiError(400, "'submission_date' must be a date like 2026-01-31") from None
    if submitted > today:
        raise ApiError(400, "'submission_date' cannot be in the future")

    dsar_id = f"DSAR-{submitted.year}-{secrets.token_hex(4).upper()}"
    request_type = require_text(body, "request_type", "Right of Access (Article 15)")
    with db_session() as conn:
        insert_row(conn, "dsar_requests", {
            "id": dsar_id,
            "subject_name": require_text(body, "subject_name"),
            "request_type": request_type,
            "submission_date": submitted.isoformat(),
            "due_date": (submitted + datetime.timedelta(days=DSAR_SLA_DAYS)).isoformat(),
            "status": "Logged",
            "dpo_assigned": user,
            "action_log": "Subject request registered.",
        })
        log_audit_entry(conn, user, role, "CREATE_DSAR", "DSAR", dsar_id, "NONE", request_type)
    return 201, {"success": True, "dsar_id": dsar_id}


POST_ROUTES = {
    "/api/checks/run": run_checks,
    "/api/analyze-spreadsheet": analyze_spreadsheet,
    "/api/risks": create_risk,
    "/api/privacy/dsar": create_dsar,
}
# Computes a result without changing any records, so read-only roles may use it.
READ_ONLY_POSTS = {"/api/analyze-spreadsheet"}


# --- PUT endpoints -----------------------------------------------------------

def fetch_or_404(conn, table: str, record_id: str, label: str):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise ApiError(404, f"{label} not found")
    return row


def update_control(control_id, body, user, role):
    changes = {field: body[field] for field in ("status", "notes", "owner", "frequency") if field in body}
    if not changes:
        raise ApiError(400, "Nothing to update")
    if "status" in changes:
        require_choice(body, "status", CONTROL_STATUSES)
    for field in ("owner", "frequency"):
        if field in changes:
            require_text(body, field)
    if not isinstance(changes.get("notes", ""), str):
        raise ApiError(400, "'notes' must be text")

    with db_session() as conn:
        control = fetch_or_404(conn, "controls", control_id, "Control")
        changed = {field: value for field, value in changes.items() if value != control[field]}
        now = utc_now()
        row = {**changes, "last_reviewed": now[:10], "updated_at": now}
        assignments = ", ".join(f"{field} = ?" for field in row)
        conn.execute(f"UPDATE controls SET {assignments} WHERE id = ?", (*row.values(), control_id))
        log_audit_entry(conn, user, role, "UPDATE_CONTROL", "CONTROL", control_id,
                        json.dumps({field: control[field] for field in changed}), json.dumps(changed))
        if "status" in changed:
            refresh_linked_risks(conn, control_id)
    return {"success": True, "control_id": control_id, "status": changes.get("status", control["status"])}


def update_soa(control_id, body, user, role):
    with db_session() as conn:
        control = fetch_or_404(conn, "controls", control_id, "Control")
        included = body.get("soa_included", bool(control["soa_included"]))
        if not isinstance(included, bool):
            raise ApiError(400, "'soa_included' must be true or false")
        justification = require_text(body, "soa_justification", control["soa_justification"])
        conn.execute(
            "UPDATE controls SET soa_included = ?, soa_justification = ?, updated_at = ? WHERE id = ?",
            (int(included), justification, utc_now(), control_id),
        )
        log_audit_entry(
            conn, user, role, "UPDATE_SOA", "CONTROL", control_id,
            f"Included:{control['soa_included']} | {control['soa_justification']}",
            f"Included:{int(included)} | {justification}",
        )
    return {"success": True, "control_id": control_id, "soa_included": included}


def update_finding(finding_id, body, user, role):
    status = require_choice(body, "status", FINDING_STATUSES)
    with db_session() as conn:
        finding = fetch_or_404(conn, "audit_findings", finding_id, "Finding")
        conn.execute("UPDATE audit_findings SET status = ? WHERE id = ?", (status, finding_id))
        log_audit_entry(conn, user, role, "UPDATE_AUDIT_FINDING", "FINDING", finding_id, finding["status"], status)
    return {"success": True, "finding_id": finding_id, "status": status}


PUT_ROUTES = {
    "controls": update_control,
    "soa": update_soa,
    "findings": update_finding,
}


# --- HTTP handling -----------------------------------------------------------

def resolve_static(path: str):
    """Return (file, MIME type) for an allowed static path, or None."""
    path = urllib.parse.unquote(path)
    if path in ("/", "/dashboard"):
        path = "/index.html"
    if path == "/dashboard/":
        path = "/dashboard/index.html"

    folder_name, _, filename = path.strip("/").rpartition("/")
    # The page is served from both "/" and "/dashboard/", so its own files work at either address.
    folder_name = {"": "dashboard", "assets": "dashboard/assets"}.get(folder_name, folder_name)
    if folder_name not in STATIC_FOLDERS:
        return None

    folder = (REPO_ROOT / folder_name).resolve()
    file = (folder / filename).resolve()
    mime = STATIC_FOLDERS[folder_name].get(file.suffix)
    if mime is None or file.parent != folder or not file.is_file():
        return None
    return file, mime


class AegisRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    def do_PUT(self):
        self._handle(self._put)

    def _get(self, path, query):
        if path in GET_ROUTES:
            return self._send_json(GET_ROUTES[path](query))
        static = resolve_static(path)
        if static is None:
            raise ApiError(404, "Not found")
        file, mime = static
        self._send(200, file.read_bytes(), mime)

    def _post(self, path, query):
        if path not in POST_ROUTES:
            raise ApiError(404, "Endpoint not found")
        user, role = self._identity()
        if path not in READ_ONLY_POSTS:
            self._require_write_role(role)
        status, data = POST_ROUTES[path](self._read_json(), user, role)
        self._send_json(data, status)

    def _put(self, path, query):
        match = re.fullmatch(r"/api/(\w+)/([^/]+)", path)
        if not match or match[1] not in PUT_ROUTES:
            raise ApiError(404, "Endpoint not found")
        user, role = self._identity()
        self._require_write_role(role)
        record_id = urllib.parse.unquote(match[2])
        self._send_json(PUT_ROUTES[match[1]](record_id, self._read_json(), user, role))

    # Shared plumbing

    def _handle(self, action):
        url = urllib.parse.urlparse(self.path)
        try:
            self.body = self._read_body()
            action(url.path, dict(urllib.parse.parse_qsl(url.query)))
        except ApiError as error:
            self._send_json({"error": str(error)}, error.status)
        except ConnectionError:
            pass  # The client went away.
        except Exception as error:
            self.log_error("Unhandled error: %r", error)
            self._send_json({"error": "Internal server error"}, 500)

    def _identity(self):
        return (
            self.headers.get("X-User-Name", "anonymous"),
            self.headers.get("X-User-Role", READ_ONLY_ROLE),
        )

    @staticmethod
    def _require_write_role(role):
        if role not in WRITE_ROLES:
            raise ApiError(403, f"Forbidden: changes need an X-User-Role of {' or '.join(WRITE_ROLES)}.")

    def _read_body(self) -> bytes:
        """Read the body before deciding anything: closing with it unread can lose the reply on Windows."""
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            raise ApiError(400, "Invalid Content-Length") from None
        if not 0 <= length <= MAX_BODY_BYTES:
            raise ApiError(413, "Request body is too large")
        return self.rfile.read(length)

    def _read_json(self) -> dict:
        # Browsers cannot send this type cross-site without permission, which blocks forged requests.
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "Content-Type must be application/json")
        try:
            body = json.loads(self.body or b"{}")
        except ValueError:
            raise ApiError(400, "Request body is not valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError(400, "Request body must be a JSON object")
        return body

    def _send_json(self, data, status=200):
        self._send(status, json.dumps(data, indent=2).encode("utf-8"), "application/json")

    def _send(self, status, body: bytes, mime: str):
        if status >= 400:
            self.close_connection = True  # An oversized body is left unread.
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


def run_server():
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), AegisRequestHandler)
    print(f"Aegis GRC running at http://{HOST}:{PORT} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Aegis GRC server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
