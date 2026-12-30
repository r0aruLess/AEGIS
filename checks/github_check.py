"""
Aegis GRC - Repository Security Check

Scans the repository for leaked secrets and basic change-control hygiene, and
maps the results to ISO/IEC 27001:2022 Annex A controls.
"""
import os
import re
import subprocess
from pathlib import Path

from backend.db import init_db
from checks.evidence_collector import save_evidence_artifact, worst_status

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_ID = "GITHUB_SEC_AUDIT"
CONTROLS = ("A.8.4", "A.8.25", "A.8.28", "A.8.32")

SECRET_PATTERNS = {
    "AWS Access Key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "Generic Private Key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "GitHub Personal Access Token": re.compile(r"ghp_[A-Za-z0-9_]{36}"),
    "Generic High Entropy Token": re.compile(
        r"(?i)(?:api[_-]?key|secret[_-]?token)\s*[:=]\s*['\"][A-Za-z0-9+/=]{20,}['\"]"
    ),
}
BINARY_SUFFIXES = {".db", ".sqlite", ".png", ".jpg", ".gif", ".mp4", ".pyc", ".exe", ".docx"}
IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv", ".cache"}


def list_repository_files(base_dir: Path) -> list:
    """Files git tracks or would add, so ignored files such as .env are not reported as leaks."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=base_dir, capture_output=True, check=True,
        )
        return [base_dir / name for name in result.stdout.decode("utf-8").split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        files = []
        for root, dirs, names in os.walk(base_dir):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
            files += [Path(root) / name for name in names]
        return files


def scan_for_secrets(base_dir: Path) -> list:
    findings = []
    for path in list_repository_files(base_dir):
        if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in SECRET_PATTERNS.items():
            matches = pattern.findall(content)
            if matches:
                findings.append({
                    "file": path.relative_to(base_dir).as_posix(),
                    "secret_type": label,
                    "occurrences": len(matches),
                })
    return findings


def check_git_hygiene(base_dir: Path) -> dict:
    return {
        "is_git_repository": (base_dir / ".git").exists(),
        "has_gitignore": (base_dir / ".gitignore").exists(),
        "ci_cd_workflows_detected": any((base_dir / ".github" / "workflows").glob("*.y*ml")),
    }


def run_github_security_check(base_dir: Path = REPO_ROOT) -> dict:
    secrets = scan_for_secrets(base_dir)
    hygiene = check_git_hygiene(base_dir)

    def verdict(ok: bool) -> str:
        return "PASSED" if ok else "WARNING"

    control_results = {
        "A.8.4": verdict(not secrets and hygiene["has_gitignore"]),  # Access to source code
        "A.8.28": verdict(not secrets),                              # Secure coding
        "A.8.25": verdict(hygiene["ci_cd_workflows_detected"]),      # Secure development life cycle
        "A.8.32": verdict(hygiene["is_git_repository"]),             # Change management
    }
    status = worst_status(control_results.values())
    summary = f"Scanned repository for secrets and CI/CD hygiene. Secret findings: {len(secrets)}. Hygiene: {hygiene}."
    telemetry = {
        "repository": base_dir.name,
        "secret_findings_count": len(secrets),
        "secret_details": secrets,
        "hygiene_metrics": hygiene,
        "status": status,
    }
    artifact = save_evidence_artifact(
        CHECK_ID, status, summary, telemetry, "GitHub Security Check Engine", control_results
    )
    return {"check_id": CHECK_ID, "status": status, "summary": summary, "artifact": artifact}


if __name__ == "__main__":
    init_db()
    res = run_github_security_check()
    print(f"GitHub Check Finished: {res['status']} | Artifact: {res['artifact']['artifact_id']}")
