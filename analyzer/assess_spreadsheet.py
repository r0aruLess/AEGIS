"""
Aegis GRC - Spreadsheet Risk & Gap Analyzer

Classifies raw audit findings to ISO 27001:2022 Annex A controls, scores inherent
and residual risk, and writes a remediation report.

    uv run python -m analyzer.assess_spreadsheet --input findings.csv --output report.csv
"""
import argparse
import csv
from pathlib import Path

from backend.db import load_controls_file
from backend.risk import calculate_defensible_risk, risk_tier, round_half_up

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = REPO_ROOT / "data" / "real_vulnerabilities_dataset.csv"
DEFAULT_OUTPUT = REPO_ROOT / "data" / "remediated_grc_audit_report.csv"

DEFAULT_LIKELIHOOD = 3
DEFAULT_IMPACT = 4
HIGH_CVSS = 7.0

# Accepted column names, in order of preference. Capitalisation in the file does not matter.
FINDING_COLUMNS = ("finding_text", "finding", "description", "threat", "text")
ID_COLUMNS = ("finding_id", "id")
LIKELIHOOD_COLUMNS = ("likelihood",)
IMPACT_COLUMNS = ("impact",)
STATUS_COLUMNS = ("control_status", "status")
CVSS_COLUMN = "cvss_base_score"

STATUS_ALIASES = {
    "PASSED": "PASSED", "IMPLEMENTED": "PASSED", "EFFECTIVE": "PASSED",
    "WARNING": "WARNING", "PARTIAL": "WARNING", "IN PROGRESS": "WARNING",
}
GAP_LABELS = {
    "PASSED": "No Gap (Control Verified)",
    "WARNING": "Partial Gap (Control Incomplete)",
    "FAILED": "Major Gap (Control Missing / Failed)",
}

CONTROL_TITLES = {control["id"]: control["title"] for control in load_controls_file("iso27001_2022.json")}

RECOMMENDATIONS = {
    "A.5.18": "Enforce quarterly user access reviews (UAR), automate SCIM deprovisioning from HRIS, and implement least-privilege role boundaries.",
    "A.5.19": "Collect annual SOC 2 Type II / ISO 27001 reports, execute third-party risk assessments, and mandate signed Data Processing Addenda (DPA).",
    "A.8.1": "Deploy corporate MDM configuration enforcing FileVault/BitLocker full-disk encryption, automated patch management, and 15-minute screen lockouts.",
    "A.8.5": "Enforce phishing-resistant FIDO2/WebAuthn multi-factor authentication (MFA) across all administrative consoles and single-sign-on (SSO) portals.",
    "A.8.8": "Configure automated CI/CD container vulnerability scanning (Trivy), establish 14-day SLA for Critical CVEs, and track patch status in Jira.",
    "A.8.12": "Enable AWS S3 Block Public Access, configure AWS Macie for automated PII discovery, and deploy endpoint DLP controls blocking unauthorized exports.",
    "A.8.13": "Enable automated cross-region database snapshot replication, enforce immutable Object Lock, and conduct bi-annual disaster recovery restore drills.",
    "A.8.20": "Restrict security groups removing 0.0.0.0/0 ingress on ports 22/5432, enable VPC flow logs, and deploy Web Application Firewall (WAF) rate limits.",
    "A.8.24": "Enforce TLS 1.3 in transit, migrate to AWS KMS AES-256 customer-managed keys (CMK) at rest, and implement automated 365-day key rotation.",
    "A.8.28": "Enforce automated Static Application Security Testing (SAST), pre-commit secret detection hooks, and mandatory peer code review before merge.",
}

# Report column -> assessment key
REPORT_COLUMNS = {
    "Finding_ID": "finding_id",
    "Finding_Description": "finding_text",
    "Predicted_ISO27001_Control": "predicted_control_id",
    "Control_Name": "control_name",
    "ML_Confidence_Pct": "model_confidence",
    "Inherent_Likelihood": "inherent_likelihood",
    "Inherent_Impact": "inherent_impact",
    "Inherent_Score": "inherent_score",
    "Inherent_Risk_Tier": "inherent_tier",
    "Control_Status": "control_status",
    "Control_Gap_Assessment": "gap_detected",
    "Control_Effectiveness_Pct": "control_effectiveness_pct",
    "Residual_Likelihood": "residual_likelihood",
    "Residual_Impact": "residual_impact",
    "Residual_Score": "residual_score",
    "Residual_Risk_Tier": "residual_tier",
    "Tailored_Remediation_Recommendation": "recommendation",
}
PERCENT_COLUMNS = {"ML_Confidence_Pct", "Control_Effectiveness_Pct"}


# --- Reading input rows ------------------------------------------------------

def _lowercase_columns(row: dict) -> dict:
    return {str(column).strip().lower(): value for column, value in row.items()}


def _first_value(row: dict, columns) -> str:
    for column in columns:
        value = str(row.get(column) or "").strip()
        if value:
            return value
    return ""


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_scale(value, default: int) -> int:
    """Convert to a 1-5 score, using the default when the value is missing or not a number."""
    number = _to_float(value)
    if number is None or number != number:  # NaN is not equal to itself
        return default
    return round_half_up(max(1, min(5, number)))


def _likelihood_and_impact(row: dict) -> tuple:
    """Scores given in the row win; a CVSS base score (0-10) fills in whatever is missing."""
    likelihood, impact = DEFAULT_LIKELIHOOD, DEFAULT_IMPACT
    cvss = _to_float(row.get(CVSS_COLUMN))
    if cvss is not None:
        likelihood = 4 if cvss >= HIGH_CVSS else 3
        impact = _to_scale(cvss / 2, DEFAULT_IMPACT)
    return (
        _to_scale(_first_value(row, LIKELIHOOD_COLUMNS), likelihood),
        _to_scale(_first_value(row, IMPACT_COLUMNS), impact),
    )


# --- Assessment --------------------------------------------------------------

def calculate_risk_and_gaps(finding_text: str, likelihood: int, impact: int, control_status: str, model) -> dict:
    """Classify one finding and score its risk. Unrecognised statuses count as FAILED."""
    control_id, confidence = model.predict_one(finding_text)
    control_name = CONTROL_TITLES.get(control_id, control_id)
    status = STATUS_ALIASES.get(str(control_status).upper().strip(), "FAILED")
    score = calculate_defensible_risk(likelihood, impact, status)

    return {
        "finding_text": finding_text,
        "predicted_control_id": control_id,
        "control_name": control_name,
        "model_confidence": round(confidence * 100, 1),
        "inherent_likelihood": likelihood,
        "inherent_impact": impact,
        "inherent_score": score.inherent_score,
        "inherent_tier": risk_tier(score.inherent_score),
        "control_status": status,
        "gap_detected": GAP_LABELS[status],
        "control_effectiveness_pct": round(score.effectiveness * 100),
        "residual_likelihood": score.residual_likelihood,
        "residual_impact": score.residual_impact,
        "residual_score": score.residual_score,
        "residual_tier": risk_tier(score.residual_score),
        "recommendation": RECOMMENDATIONS.get(
            control_id,
            "Implement baseline technical safeguards and verify compliance against "
            f"ISO/IEC 27001:2022 Control {control_id} ({control_name}).",
        ),
    }


def assess_rows(rows, model) -> list:
    """Assess every row that has finding text. Rows without any are left out."""
    results = []
    for number, row in enumerate(rows, start=1):
        row = _lowercase_columns(row)
        finding = _first_value(row, FINDING_COLUMNS)
        if not finding:
            continue
        likelihood, impact = _likelihood_and_impact(row)
        status = _first_value(row, STATUS_COLUMNS) or "FAILED"
        assessment = calculate_risk_and_gaps(finding, likelihood, impact, status, model)
        assessment["finding_id"] = _first_value(row, ID_COLUMNS) or f"AUD-{number:03d}"
        results.append(assessment)
    return results


# --- Command line ------------------------------------------------------------

def write_report(results: list, output_path: Path):
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(REPORT_COLUMNS)
        for result in results:
            writer.writerow([
                f"{result[key]}%" if column in PERCENT_COLUMNS else result[key]
                for column, key in REPORT_COLUMNS.items()
            ])


def process_audit_spreadsheet(input_path=DEFAULT_INPUT, output_path=DEFAULT_OUTPUT) -> list:
    from ml_engine.train_model import get_trained_classifier

    with open(input_path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    results = assess_rows(rows, get_trained_classifier())
    write_report(results, Path(output_path))

    print("AEGIS GRC spreadsheet assessment completed")
    print(f"  Assessed findings:       {len(results)} of {len(rows)} rows")
    print(f"  High/Critical inherent:  {sum(r['inherent_score'] >= 12 for r in results)}")
    print(f"  Identified control gaps: {sum(r['control_status'] != 'PASSED' for r in results)}")
    print(f"  Report:                  {output_path}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AEGIS GRC spreadsheet risk & gap analyzer")
    parser.add_argument("--input", "-i", default=DEFAULT_INPUT, help="input CSV of findings")
    parser.add_argument("--output", "-o", default=DEFAULT_OUTPUT, help="output CSV report")
    args = parser.parse_args()
    process_audit_spreadsheet(args.input, args.output)
