"""
Aegis GRC - Infrastructure & Environment Security Check

Tests the integrity of this installation's database, audit ledger, TLS defaults and
backups, and maps the results to ISO/IEC 27001:2022 Annex A controls.
"""
import datetime
import sqlite3
import ssl

from backend import db
from checks.evidence_collector import save_evidence_artifact, worst_status

CHECK_ID = "INFRA_SEC_AUDIT"
CONTROLS = ("A.5.33", "A.8.13", "A.8.15", "A.8.24")

BACKUP_MAX_AGE_DAYS = 7
MIN_CIPHER_BITS = 128


def audit_database_integrity() -> dict:
    try:
        with db.db_session() as conn:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.Error as error:
        return {"status": "FAILED", "details": str(error)}
    return {"status": "PASSED" if result == "ok" else "FAILED", "details": result}


def audit_ledger_integrity() -> dict:
    """Recompute the audit trail's hash chain."""
    try:
        with db.db_session() as conn:
            result = db.verify_audit_chain(conn)
    except sqlite3.Error as error:
        return {"status": "FAILED", "details": str(error)}
    return {"status": "PASSED" if result["valid"] else "FAILED", **result}


def audit_cryptographic_ciphers() -> dict:
    """Check that this runtime's default TLS settings refuse old protocols and weak ciphers."""
    context = ssl.create_default_context()
    weak = [c["name"] for c in context.get_ciphers() if c["strength_bits"] < MIN_CIPHER_BITS]
    modern = context.minimum_version >= ssl.TLSVersion.TLSv1_2
    return {
        "status": "PASSED" if modern and not weak else "WARNING",
        "minimum_tls_version": context.minimum_version.name,
        "weak_ciphers": weak,
    }


def audit_backup_posture() -> dict:
    """Look for a recent database copy in the `backups` folder beside the database."""
    backups = list((db.DB_PATH.parent / "backups").glob("*.db"))
    if not backups:
        return {"status": "WARNING", "details": "No database backup found."}
    newest = max(backups, key=lambda path: path.stat().st_mtime)
    modified = datetime.datetime.fromtimestamp(newest.stat().st_mtime, datetime.timezone.utc)
    age_days = (datetime.datetime.now(datetime.timezone.utc) - modified).days
    return {
        "status": "PASSED" if age_days <= BACKUP_MAX_AGE_DAYS else "WARNING",
        "details": f"Newest backup {newest.name} is {age_days} day(s) old.",
    }


def run_infrastructure_security_check() -> dict:
    database = audit_database_integrity()
    ledger = audit_ledger_integrity()
    crypto = audit_cryptographic_ciphers()
    backup = audit_backup_posture()

    control_results = {
        "A.5.33": database["status"],  # Protection of records
        "A.8.15": ledger["status"],    # Logging
        "A.8.24": crypto["status"],    # Use of cryptography
        "A.8.13": backup["status"],    # Information backup
    }
    status = worst_status(control_results.values())
    summary = (
        f"Infrastructure check completed. Database: {database['status']}. Audit ledger: {ledger['status']}. "
        f"TLS: {crypto['status']}. Backup: {backup['status']}."
    )
    telemetry = {
        "database_audit": database,
        "ledger_audit": ledger,
        "cryptographic_audit": crypto,
        "backup_audit": backup,
        "status": status,
    }
    artifact = save_evidence_artifact(
        CHECK_ID, status, summary, telemetry, "Infrastructure Security Check Engine", control_results
    )
    return {"check_id": CHECK_ID, "status": status, "summary": summary, "artifact": artifact}


if __name__ == "__main__":
    db.init_db()
    res = run_infrastructure_security_check()
    print(f"Infra Check Finished: {res['status']} | Artifact: {res['artifact']['artifact_id']}")
