"""
Aegis GRC - Sample Register Data

Fictional records for demos. They are never loaded automatically; run
`python -m backend.db --with-samples` to add them.
"""

# id, title, category, inherent likelihood, inherent impact, control id, treatment, owner, status
RISKS = [
    ("RSK-01", "Ransomware infection and production database extortion", "Cybersecurity", 4, 5, "A.8.7", "Mitigate", "SOC Lead", "In Progress"),
    ("RSK-02", "Privileged credential harvesting via phishing", "Identity", 4, 5, "A.8.5", "Mitigate", "IT Security Lead", "Mitigated"),
    ("RSK-03", "Accidental PII data leak via public S3 bucket", "Cloud / Privacy", 3, 5, "A.8.12", "Mitigate", "DevSecOps Lead", "Mitigated"),
    ("RSK-04", "Upstream open-source supply chain package compromise", "Software Engineering", 4, 4, "A.5.21", "Mitigate", "DevSecOps Lead", "Mitigated"),
    ("RSK-05", "Catastrophic cloud region outage causing prolonged downtime", "Resilience", 3, 5, "A.5.30", "Mitigate", "Head of Infrastructure", "Review Needed"),
    ("RSK-06", "Statutory non-compliance with DPDP Act 2023 / GDPR cross-border", "Regulatory / Privacy", 3, 5, "PIMS.A.3.1", "Mitigate", "DPO", "Mitigated"),
    ("RSK-07", "Stale ex-employee access tokens in GitHub / Cloud IAM", "Access Control", 4, 4, "A.5.18", "Mitigate", "IT Security Lead", "In Progress"),
    ("RSK-08", "Critical third-party payment processor outage", "Third Party", 2, 4, "A.5.19", "Transfer", "Vendor Risk Lead", "Accepted")
]

ROPA_ACTIVITIES = [
    ("ROPA-01", "User Authentication & Identity Federation", "Engineering", "Joint Controller", "Email, Hashed Password, MFA Tokens, IP Address", "Registered Application Users", "Contract Performance (GDPR Art 6(1)(b))", "Duration of active account + 30 days post-deletion", "None (Stored within National AWS Region)", "AES-256 at rest, TLS 1.3 in transit, Bcrypt key derivation"),
    ("ROPA-02", "Customer Billing & Payment Invoicing", "Finance", "Controller", "Billing Address, Tax ID, Last 4 digits of CC, Transaction Logs", "Subscribed B2B Customers", "Legal Obligation (Tax Code) & Contract", "7 years (Statutory financial ledger retention)", "US Adequacy / Standard Contractual Clauses (Stripe Inc.)", "PCI-DSS Level 1 tokenization via payment gateway"),
    ("ROPA-03", "Employee Recruitment & Background Screening", "Human Resources", "Controller", "Full Name, Resume, Criminal History Check, Educational Verifications", "Job Applicants", "Consent & Legitimate Interest", "1 year for unsuccessful candidates; duration of employment for hires", "None", "Restricted HR Okta Group, Role-Based Access Control"),
    ("ROPA-04", "Customer Support Helpdesk Inquiries", "Customer Success", "Controller", "Name, Business Email, Support Ticket Narrative, System Diagnostics", "Client IT Administrators", "Legitimate Interest", "3 years post-resolution", "Adequacy Decision (Zendesk / AWS)", "End-to-End Encryption, DLP regex redaction of credentials")
]

DSAR_REQUESTS = [
    ("DSAR-2026-001", "Dr. Alexander Wright", "Right of Access (Article 15)", "2026-11-01", "2026-12-01", "Completed", "Data Protection Officer", "Identity verified via 2FA. Telemetry archive dispatched securely."),
    ("DSAR-2026-002", "Elena Rostova", "Right to Erasure (Article 17)", "2026-11-10", "2026-12-10", "In Progress", "Data Protection Officer", "Identity verified. S3 lifecycle deletion job scheduled. Backup purge pending."),
    ("DSAR-2026-003", "Marcus Chen", "Right to Rectification (Article 16)", "2026-11-15", "2026-12-15", "Under Review", "Lead Database Administrator", "Customer profile contact details correction in progress.")
]

VENDORS = [
    ("VND-01", "Amazon Web Services (AWS)", "Cloud Infrastructure (IaaS)", "Tier 1 - Critical", "All Production Data, Backups, Encryption Keys", 1, 1, 1, 98, "2026-09-15", "Approved"),
    ("VND-02", "Okta Inc.", "Identity & Access Provider (IDaaS)", "Tier 1 - Critical", "Corporate Employee Directory, SSO Tokens, MFA State", 1, 1, 1, 95, "2026-08-20", "Approved"),
    ("VND-03", "GitHub (Microsoft)", "Source Code Hosting & CI/CD", "Tier 1 - Critical", "Proprietary Source Code, Build Secrets", 1, 1, 1, 96, "2026-07-10", "Approved"),
    ("VND-04", "Datadog Inc.", "Observability & SIEM Logging", "Tier 2 - High", "Server Telemetry, Application Logs, Metric Metadata", 1, 1, 1, 92, "2026-05-30", "Approved"),
    ("VND-05", "Checkr Inc.", "Employee Background Verification", "Tier 3 - Medium", "Candidate SSN, Criminal Records, Employment History", 1, 0, 1, 88, "2026-04-12", "Approved")
]

AI_SYSTEMS = [
    ("AI-SYS-01", "Customer Support Response Synthesizer", "Generative response drafting for customer support tickets", "LLM (Gemini 1.5 Flash / Claude 3.5)", "Specific Transparency / Limited Risk", 1, "RAG filtering, PII redaction proxy, human approval required before sending", "Operational", "2026-10-01"),
    ("AI-SYS-02", "Automated Candidate Resume Screening Engine", "Automated resume parsing and applicant qualification ranking", "Custom Embedding Model + Gradient Boosted Decision Trees", "High Risk", 1, "Statistical demographic parity audit, bias mitigation, manual human recruiter override", "Under Review", "2026-09-18"),
    ("AI-SYS-03", "Static Code Security & Style Assistant", "Real-time vulnerability and security flaw detection during IDE coding", "Local AST Classifier & Pre-trained Transformer", "Minimal / No Risk", 1, "Air-gapped repository scanning, zero external telemetry egress", "Operational", "2026-11-05")
]

AUDIT_FINDINGS = [
    ("mNC-01", "ISO/IEC 27001:2022", "A.8.13", "Minor Non-Conformity", "Backup Restoration Verification Timeout",
     "Review of Q1 2026 disaster recovery drill logs showed automated database restoration script timed out at step 4.",
     "Network ACL changes applied in February 2026 blocked cross-VPC peering routes for test restore workers.",
     "Deploy automated test restore runner in isolated staging VPC with explicit IAM permissions. Re-run drill.",
     "Head of Infrastructure", "2026-06-15", "Open"),
    ("mNC-02", "ISO/IEC 27001:2022", "A.5.18", "Minor Non-Conformity", "Stale Ex-Employee IAM Service Account Keys",
     "Five legacy AWS IAM programmatic access keys generated by exited contractor remained active without rotation.",
     "Manual offboarding checklist failed to correlate user-generated IAM programmatic access keys.",
     "Deploy AWS Config rule iam-user-unused-credentials-check with auto-remediation Lambda to disable keys > 30 days old.",
     "IT Security Lead", "2026-06-01", "In Progress"),
    ("OFI-01", "ISO/IEC 27701:2025", "Clause 6.1.2", "Opportunity for Improvement", "Decouple Privacy Risk Impact from Corporate Asset Loss",
     "Current risk register evaluates privacy impacts on corporate brand reputation alongside data subject harm.",
     "Legacy 2019 extension methodology conflated corporate CIA impact with fundamental rights of PII principals.",
     "Establish independent privacy impact scoring matrix dedicated solely to data subject harms for ISO 27701:2025.",
     "Data Protection Officer", "2026-07-01", "Under Review")
]

# Rows below are complete table rows, in schema column order.
SAMPLE_TABLES = {
    "ropa_activities": ROPA_ACTIVITIES,
    "dsar_requests": DSAR_REQUESTS,
    "vendors": VENDORS,
    "ai_systems": AI_SYSTEMS,
    "audit_findings": AUDIT_FINDINGS,
}
