"""
Aegis GRC - Database Engine & Hash-Chained Audit Ledger

SQLite in WAL mode. Set AEGIS_DB_PATH to use a different database file.
"""
import argparse
import datetime
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from backend import sample_data
from backend.risk import calculate_defensible_risk

BACKEND_DIR = Path(__file__).resolve().parent
CONTROLS_DIR = BACKEND_DIR.parent / "controls"
SCHEMA_PATH = BACKEND_DIR / "schema.sql"
DB_PATH = Path(os.environ.get("AEGIS_DB_PATH", BACKEND_DIR / "aegis_grc.db"))

GENESIS_HASH = "0" * 64


# --- Connections and helpers -------------------------------------------------

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def db_session():
    """Yield a connection that commits on success, rolls back on error, and always closes."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def hash_data(data: str) -> str:
    """Compute SHA-256 hash of UTF-8 string."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def insert_row(conn, table: str, row: dict):
    """Insert a dict as a row. Table and column names must come from code, never from input."""
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(row.values()))


# --- Audit ledger ------------------------------------------------------------

def _audit_hashes(prev_hash, user, role, action, target_type, target_id, prior, new, timestamp):
    evidence_hash = hash_data(f"{user}|{role}|{action}|{target_type}|{target_id}|{prior}|{new}|{timestamp}")
    entry_hash = hash_data(f"{prev_hash}|{evidence_hash}|{timestamp}")
    return evidence_hash, entry_hash


def log_audit_entry(conn, user: str, role: str, action: str, target_type: str, target_id: str, prior_val, new_val):
    """
    Append an entry to the hash-chained ledger.

    The caller commits, so a change and its audit entry are saved together or not at all.
    """
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")  # Lock first, or two writers could link to the same entry.
    last = conn.execute("SELECT entry_hash FROM audit_trail ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = last["entry_hash"] if last else GENESIS_HASH
    timestamp = utc_now()
    prior, new = str(prior_val), str(new_val)
    evidence_hash, entry_hash = _audit_hashes(
        prev_hash, user, role, action, target_type, target_id, prior, new, timestamp
    )
    insert_row(conn, "audit_trail", {
        "timestamp": timestamp,
        "user": user,
        "role": role,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "prior_value": prior,
        "new_value": new,
        "evidence_hash": evidence_hash,
        "prev_hash": prev_hash,
        "entry_hash": entry_hash,
    })


def verify_audit_chain(conn) -> dict:
    """Recompute every hash in the ledger and report the first entry that does not match."""
    prev_hash = GENESIS_HASH
    count = 0
    for row in conn.execute("SELECT * FROM audit_trail ORDER BY id"):
        evidence_hash, entry_hash = _audit_hashes(
            prev_hash, row["user"], row["role"], row["action"], row["target_type"],
            row["target_id"], row["prior_value"], row["new_value"], row["timestamp"],
        )
        if (row["prev_hash"], row["evidence_hash"], row["entry_hash"]) != (prev_hash, evidence_hash, entry_hash):
            return {"valid": False, "entries_checked": count, "first_invalid_id": row["id"]}
        prev_hash = entry_hash
        count += 1
    return {"valid": True, "entries_checked": count, "first_invalid_id": None}


# --- Risk register -----------------------------------------------------------

def refresh_linked_risks(conn, control_id: str):
    """Rescore every risk that relies on a control, after that control's status changes."""
    control = conn.execute("SELECT status FROM controls WHERE id = ?", (control_id,)).fetchone()
    risks = conn.execute("SELECT * FROM risks WHERE control_id = ?", (control_id,)).fetchall()
    for risk in risks:
        score = calculate_defensible_risk(
            risk["inherent_likelihood"], risk["inherent_impact"], control["status"], risk["treatment"]
        )
        conn.execute(
            """
            UPDATE risks
            SET control_effectiveness = ?, residual_likelihood = ?, residual_impact = ?,
                residual_score = ?, updated_at = ?
            WHERE id = ?
            """,
            (score.effectiveness, score.residual_likelihood, score.residual_impact,
             score.residual_score, utc_now(), risk["id"]),
        )


def insert_risk(conn, *, risk_id, title, category, likelihood, impact, control_id, treatment, owner, status):
    """Score a risk against its control's current status and add it to the register."""
    control = conn.execute("SELECT status FROM controls WHERE id = ?", (control_id,)).fetchone()
    if control is None:
        raise ValueError(f"Unknown control: {control_id}")
    score = calculate_defensible_risk(likelihood, impact, control["status"], treatment)
    insert_row(conn, "risks", {
        "id": risk_id,
        "title": title,
        "category": category,
        "inherent_likelihood": likelihood,
        "inherent_impact": impact,
        "inherent_score": score.inherent_score,
        "control_id": control_id,
        "control_effectiveness": score.effectiveness,
        "residual_likelihood": score.residual_likelihood,
        "residual_impact": score.residual_impact,
        "residual_score": score.residual_score,
        "treatment": treatment,
        "owner": owner,
        "status": status,
        "updated_at": utc_now(),
    })
    return score


# --- Initialisation and seeding ----------------------------------------------

def load_controls_file(filename: str):
    return json.loads((CONTROLS_DIR / filename).read_text(encoding="utf-8"))


def _iso27001_row(item: dict) -> dict:
    return {
        "id": item["id"],
        "framework": "ISO-27001",
        "theme": item["theme"],
        "title": item["title"],
        "objective": item["objective"],
        "control_type": item.get("control_type", "Preventive"),
        "properties": json.dumps(item.get("properties", [])),
        "concepts": json.dumps(item.get("concepts", [])),
        "capability": item.get("capability", "Governance"),
        "domain": item.get("domain", "Governance_and_Ecosystem"),
        "owner": item["owner"],
        "frequency": item["frequency"],
        "evidence_source": item["evidence_source"],
        "status": item["status"],
        "inherent_likelihood": item.get("inherent_likelihood", 3),
        "inherent_impact": item.get("inherent_impact", 4),
        "soa_included": int(item["soa_included"]),
        "soa_justification": item["soa_justification"],
        "notes": item.get("notes", "Baseline established."),
    }


def _iso27701_row(item: dict) -> dict:
    transition_note = item.get("transition_note", "")
    return {
        "id": item["id"],
        "framework": "ISO-27701",
        "theme": item.get("role", "PII Controller"),
        "title": item["title"],
        "objective": item["objective"],
        "control_type": "Preventive",
        "properties": json.dumps(["Confidentiality"]),
        "concepts": json.dumps(["Protect"]),
        "capability": "Legal_and_compliance",
        "domain": "Governance_and_Ecosystem",
        "owner": item.get("owner", "Data Protection Officer"),
        "frequency": "Quarterly",
        "evidence_source": "OneTrust / DocuSign / AWS VPC Logs",
        "status": item["status"],
        "inherent_likelihood": item.get("inherent_likelihood", 3),
        "inherent_impact": item.get("inherent_impact", 5),
        "soa_included": 1,
        "soa_justification": f"Required for ISO/IEC 27701:2025 PIMS standalone compliance. {transition_note}".strip(),
        "notes": transition_note or "PIMS 2025 alignment",
    }


def seed_controls(conn):
    """Load the ISO 27001 and 27701 control catalogues."""
    rows = [_iso27001_row(item) for item in load_controls_file("iso27001_2022.json")]
    rows += [_iso27701_row(item) for item in load_controls_file("iso27701_2025.json")]
    today = datetime.date.today().isoformat()
    for row in rows:
        insert_row(conn, "controls", {**row, "last_reviewed": today, "updated_at": utc_now()})
    log_audit_entry(conn, "system_seed", "Admin", "INITIALIZE_DATABASE", "SYSTEM", "AEGIS_CORE",
                    "None", "ISO 27001:2022 & 27701:2025 Baseline Seeded")


def init_db():
    """Create any missing tables, and load the control catalogues into a new database."""
    with db_session() as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        if conn.execute("SELECT COUNT(*) FROM controls").fetchone()[0] == 0:
            seed_controls(conn)


def load_sample_data():
    """Fill empty registers with fictional demo records. Registers that hold data are left alone."""
    with db_session() as conn:
        for table, rows in sample_data.SAMPLE_TABLES.items():
            if conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0:
                placeholders = ", ".join("?" for _ in rows[0])
                conn.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)

        if conn.execute("SELECT COUNT(*) FROM risks").fetchone()[0] == 0:
            for risk_id, title, category, likelihood, impact, control_id, treatment, owner, status in sample_data.RISKS:
                insert_risk(conn, risk_id=risk_id, title=title, category=category, likelihood=likelihood,
                            impact=impact, control_id=control_id, treatment=treatment, owner=owner, status=status)

        log_audit_entry(conn, "system_seed", "Admin", "LOAD_SAMPLE_DATA", "SYSTEM", "AEGIS_CORE",
                        "None", "Fictional demo records loaded into empty registers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialise the Aegis GRC database")
    parser.add_argument("--with-samples", action="store_true", help="also load fictional demo records")
    args = parser.parse_args()

    init_db()
    if args.with_samples:
        load_sample_data()
    print(f"Aegis GRC database ready: {DB_PATH}")
