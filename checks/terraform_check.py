"""
Aegis GRC - Shift-Left Terraform Compliance Scanner

Finds common misconfigurations in Terraform files before deployment and maps them
to ISO/IEC 27001:2022 Annex A controls.
"""
import re
from pathlib import Path

from backend.db import init_db
from checks.evidence_collector import save_evidence_artifact

REPO_ROOT = Path(__file__).resolve().parent.parent
TF_DIR = REPO_ROOT / "terraform"
CHECK_ID = "TERRAFORM_IAC_AUDIT"
CONTROLS = ("A.5.9", "A.5.23", "A.8.9", "A.8.20", "A.8.24")

# SSH, RDP, PostgreSQL, MySQL, MongoDB
SENSITIVE_PORTS = (22, 3389, 5432, 3306, 27017)
TAGGED_RESOURCES = ("aws_s3_bucket", "aws_security_group")

STRING_OR_COMMENT = re.compile(r'("(?:\\.|[^"\\\n])*")|#[^\n]*|//[^\n]*|/\*.*?\*/', re.DOTALL)
RESOURCE_HEADER = r'resource\s+"([\w-]+)"\s+"([\w-]+)"'
PUBLIC_CIDR = re.compile(r'"(?:0\.0\.0\.0/0|::/0)"')


# --- Parsing -----------------------------------------------------------------

def _strip_comments(content: str) -> str:
    return STRING_OR_COMMENT.sub(lambda m: m.group(1) or "", content)


def _find_blocks(content: str, header: str):
    """Yield (header match, block body) for each `header { ... }`, matching nested braces."""
    for match in re.finditer(header + r"\s*\{", content):
        depth, end = 1, match.end()
        while depth and end < len(content):
            depth += {"{": 1, "}": -1}.get(content[end], 0)
            end += 1
        yield match, content[match.end():end - 1]


def _load_resources(tf_dir: Path):
    """Return (file names, resources), with each resource as (file, type, name, body)."""
    files = sorted(tf_dir.glob("*.tf"))
    resources = [
        (path.name, match.group(1), match.group(2), body)
        for path in files
        for match, body in _find_blocks(_strip_comments(path.read_text(encoding="utf-8")), RESOURCE_HEADER)
    ]
    return [path.name for path in files], resources


# --- Rules -------------------------------------------------------------------

def _finding(file, rule, severity, title, control_id, remediation) -> dict:
    return {
        "file": file,
        "rule_id": f"AEGIS-TF-RULE-{rule}",
        "severity": severity,
        "title": title,
        "control_id": control_id,
        "remediation": remediation,
    }


def _ingress_rules(resource_type: str, body: str) -> list:
    if resource_type == "aws_security_group":
        return [block for _, block in _find_blocks(body, r"\bingress")]
    if resource_type == "aws_vpc_security_group_ingress_rule":
        return [body]
    if resource_type == "aws_security_group_rule" and re.search(r'\btype\s*=\s*"ingress"', body):
        return [body]
    return []


def _exposed_ports(rule: str) -> list:
    """Sensitive ports that an ingress rule opens to the whole internet."""
    if not PUBLIC_CIDR.search(rule):
        return []
    if re.search(r'\b(?:ip_)?protocol\s*=\s*"(?:-1|all)"', rule):
        return list(SENSITIVE_PORTS)
    from_port = re.search(r"\bfrom_port\s*=\s*(\d+)", rule)
    to_port = re.search(r"\bto_port\s*=\s*(\d+)", rule)
    if not (from_port and to_port):
        return []
    return [port for port in SENSITIVE_PORTS if int(from_port[1]) <= port <= int(to_port[1])]


def check_public_ingress(resources) -> list:
    return [
        _finding(file, "01", "HIGH", f"Unrestricted Ingress to Sensitive Port {port}", "A.8.20",
                 f"Restrict CIDR block for port {port} to authorized VPN or VPC boundaries.")
        for file, resource_type, _, body in resources
        for rule in _ingress_rules(resource_type, body)
        for port in _exposed_ports(rule)
    ]


def check_bucket_encryption(resources) -> list:
    encrypted = {
        name
        for _, resource_type, _, body in resources
        if resource_type == "aws_s3_bucket_server_side_encryption_configuration"
        for name in re.findall(r"\bbucket\s*=\s*aws_s3_bucket\.([\w-]+)\.", body)
    }
    return [
        _finding(file, "02", "MEDIUM", f"S3 Bucket '{name}' Missing Server-Side Encryption Configuration", "A.8.24",
                 "Attach an 'aws_s3_bucket_server_side_encryption_configuration' resource with AES-256 or KMS.")
        for file, resource_type, name, _ in resources
        if resource_type == "aws_s3_bucket" and name not in encrypted
    ]


def check_environment_tags(resources) -> list:
    return [
        _finding(file, "03", "LOW", f"Resource '{resource_type}.{name}' Missing Mandatory 'Environment' Tag", "A.5.9",
                 "Apply standardized tags (Environment, Owner, DataClassification) to all resources.")
        for file, resource_type, name, body in resources
        if resource_type in TAGGED_RESOURCES and not re.search(r'\bEnvironment"?\s*=', body)
    ]


# --- Scan --------------------------------------------------------------------

def scan_terraform_security(tf_dir: Path = TF_DIR) -> dict:
    files, resources = _load_resources(tf_dir)
    findings = [
        *check_public_ingress(resources),
        *check_bucket_encryption(resources),
        *check_environment_tags(resources),
    ]
    # Having nothing to scan is missing evidence, not a pass.
    return {
        "status": "PASSED" if files and not findings else "WARNING",
        "findings_count": len(findings),
        "findings": findings,
        "files_evaluated": files,
    }


def _control_results(scan: dict) -> dict:
    if not scan["files_evaluated"]:
        return {}
    failing = {finding["control_id"] for finding in scan["findings"]}
    results = {cid: "WARNING" if cid in failing else "PASSED" for cid in ("A.5.9", "A.8.20", "A.8.24")}
    # Configuration management and cloud service security depend on the whole scan.
    return {**results, "A.8.9": scan["status"], "A.5.23": scan["status"]}


def run_terraform_compliance_check(tf_dir: Path = TF_DIR) -> dict:
    scan = scan_terraform_security(tf_dir)
    status = scan["status"]
    summary = (
        f"Terraform shift-left scan completed across {len(scan['files_evaluated'])} file(s). "
        f"Total findings: {scan['findings_count']}."
    )
    telemetry = {"iac_framework": "Terraform (AWS Provider)", "scan_results": scan, "status": status}
    artifact = save_evidence_artifact(
        CHECK_ID, status, summary, telemetry, "Terraform IaC Compliance Scanner", _control_results(scan)
    )
    return {
        "check_id": CHECK_ID,
        "status": status,
        "summary": summary,
        "findings": scan["findings"],
        "artifact": artifact,
    }


if __name__ == "__main__":
    init_db()
    res = run_terraform_compliance_check()
    print(f"Terraform Scan Result: {res['status']} | Findings: {len(res['findings'])} | Artifact: {res['artifact']['artifact_id']}")
