"""
Aegis GRC - Evidence Artifact Engine

Stores check telemetry as SHA-256 fingerprinted evidence and applies each check's
verdict to the controls it tested. Set AEGIS_EVIDENCE_DIR to use another folder.
"""
import datetime
import json
import os
import re
import uuid
from pathlib import Path

from backend.db import db_session, hash_data, insert_row, log_audit_entry, refresh_linked_risks

REPO_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = Path(os.environ.get("AEGIS_EVIDENCE_DIR", REPO_ROOT / "evidence"))

# Best to worst. EXEMPT is a management decision, so checks never set or replace it.
STATUS_SEVERITY = ("PASSED", "WARNING", "FAILED")

# Notes written by earlier versions, which piled up on every run.
LEGACY_NOTE = re.compile(
    r"\s*\[AUTOMATED AUDIT\]: Scanned by Aegis GRC\. SHA256 Evidence: \w+\.\.\. (?:Findings: \d+|Status: \w+)"
    r"|\s*\[IAC AUDIT\]: Scanned \d+ \.tf files\. Findings: \d+\. SHA256: \w+\.\.\."
)


def worst_status(statuses) -> str:
    return max(statuses, key=STATUS_SEVERITY.index)


def fingerprint(telemetry: dict) -> str:
    return hash_data(json.dumps(telemetry, sort_keys=True, indent=2))


def save_evidence_artifact(
    check_id: str,
    status: str,
    summary: str,
    telemetry: dict,
    verified_by: str = "Automated GRC Pipeline",
    control_results: dict | None = None,
) -> dict:
    """
    Save evidence to disk and to the database.

    control_results maps each control ID the check actually tested to its status.
    """
    if control_results:
        telemetry = {**telemetry, "control_results": control_results}

    now = datetime.datetime.now(datetime.timezone.utc)
    sha256_hash = fingerprint(telemetry)
    artifact = {
        # The clock can return the same time twice in a row, so the random part keeps IDs unique.
        "artifact_id": f"EVD-{now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}-{check_id}",
        "check_id": check_id,
        "timestamp": now.isoformat(),
        "status": status,
        "summary": summary,
        "sha256_fingerprint": sha256_hash,
        "verified_by": verified_by,
        "telemetry": telemetry,
    }
    artifact_path = EVIDENCE_DIR / f"{artifact['artifact_id']}.json"

    with db_session() as conn:
        insert_row(conn, "evidence_artifacts", {
            "id": artifact["artifact_id"],
            "check_id": check_id,
            "timestamp": artifact["timestamp"],
            "status": status,
            "summary": summary,
            "payload_json": json.dumps(telemetry, sort_keys=True, indent=2),
            "sha256_hash": sha256_hash,
            "verified_by": verified_by,
        })
        log_audit_entry(conn, verified_by, "System", "COLLECT_EVIDENCE", "CHECK", check_id, "NONE", sha256_hash)
        for control_id in control_results or {}:
            _update_control(conn, control_id, check_id, verified_by, sha256_hash)

        # Written last: if it fails, the database changes roll back with it.
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        with open(artifact_path, "x", encoding="utf-8") as f:
            json.dump(artifact, f, indent=2)

    return {
        "artifact_id": artifact["artifact_id"],
        "file_path": str(artifact_path),
        "sha256_hash": sha256_hash,
        "status": status,
        "summary": summary,
    }


def load_evidence_artifacts() -> list:
    """Read all evidence files, newest first, checking each against its fingerprint."""
    artifacts = []
    for path in EVIDENCE_DIR.glob("*.json"):
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
            artifact["integrity_verified"] = fingerprint(artifact["telemetry"]) == artifact["sha256_fingerprint"]
            artifacts.append(artifact)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Skipping unreadable evidence file {path.name}: {error}")
    return sorted(artifacts, key=lambda a: a.get("timestamp", ""), reverse=True)


def _combined_status(conn, control_id: str) -> str:
    """Worst verdict across the latest run of every check that tests this control."""
    latest_runs = conn.execute(
        "SELECT payload_json, MAX(rowid) FROM evidence_artifacts GROUP BY check_id"
    )
    verdicts = [json.loads(run["payload_json"]).get("control_results", {}).get(control_id) for run in latest_runs]
    return worst_status(v for v in verdicts if v)


def _update_control(conn, control_id: str, check_id: str, engine: str, sha256_hash: str):
    control = conn.execute("SELECT status, notes FROM controls WHERE id = ?", (control_id,)).fetchone()
    if control is None or control["status"] == "EXEMPT":
        return

    status = _combined_status(conn, control_id)
    now = datetime.datetime.now(datetime.timezone.utc)
    conn.execute(
        "UPDATE controls SET status = ?, notes = ?, last_reviewed = ?, updated_at = ? WHERE id = ?",
        (status, _replace_note(control["notes"] or "", check_id, sha256_hash),
         now.date().isoformat(), now.isoformat(), control_id),
    )
    log_audit_entry(conn, engine, "System", "AUTO_UPDATE_CONTROL", "CONTROL", control_id, control["status"], status)
    refresh_linked_risks(conn, control_id)


def _replace_note(notes: str, check_id: str, sha256_hash: str) -> str:
    """Keep one automated note per check, and leave everything people wrote."""
    notes = LEGACY_NOTE.sub("", notes)
    notes = re.sub(rf"\s*\[{re.escape(check_id)}\]: SHA256 \w+\.\.\.", "", notes)
    return f"{notes} [{check_id}]: SHA256 {sha256_hash[:12]}...".strip()
