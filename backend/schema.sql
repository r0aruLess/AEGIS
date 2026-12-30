-- Framework controls
CREATE TABLE IF NOT EXISTS controls (
    id TEXT PRIMARY KEY,
    framework TEXT NOT NULL,
    theme TEXT NOT NULL,
    title TEXT NOT NULL,
    objective TEXT NOT NULL,
    control_type TEXT,
    properties TEXT,
    concepts TEXT,
    capability TEXT,
    domain TEXT,
    owner TEXT NOT NULL,
    frequency TEXT NOT NULL,
    evidence_source TEXT NOT NULL,
    status TEXT NOT NULL,
    inherent_likelihood INTEGER NOT NULL,
    inherent_impact INTEGER NOT NULL,
    soa_included INTEGER NOT NULL DEFAULT 1,
    soa_justification TEXT,
    notes TEXT,
    last_reviewed TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Hash-chained audit ledger
CREATE TABLE IF NOT EXISTS audit_trail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    user TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    prior_value TEXT,
    new_value TEXT,
    evidence_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

-- 5x5 risk register
CREATE TABLE IF NOT EXISTS risks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    inherent_likelihood INTEGER NOT NULL,
    inherent_impact INTEGER NOT NULL,
    inherent_score INTEGER NOT NULL,
    control_id TEXT,
    control_effectiveness REAL NOT NULL DEFAULT 0.0,
    residual_likelihood INTEGER NOT NULL,
    residual_impact INTEGER NOT NULL,
    residual_score INTEGER NOT NULL,
    treatment TEXT NOT NULL,
    owner TEXT NOT NULL,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Evidence artifacts
CREATE TABLE IF NOT EXISTS evidence_artifacts (
    id TEXT PRIMARY KEY,
    check_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    sha256_hash TEXT NOT NULL,
    verified_by TEXT NOT NULL
);

-- Records of Processing Activities (GDPR Art. 30)
CREATE TABLE IF NOT EXISTS ropa_activities (
    id TEXT PRIMARY KEY,
    activity_name TEXT NOT NULL,
    department TEXT NOT NULL,
    controller_role TEXT NOT NULL,
    data_categories TEXT NOT NULL,
    data_subjects TEXT NOT NULL,
    legal_basis TEXT NOT NULL,
    retention_period TEXT NOT NULL,
    cross_border_transfer TEXT NOT NULL,
    security_measures TEXT NOT NULL
);

-- Data Subject Access Requests
CREATE TABLE IF NOT EXISTS dsar_requests (
    id TEXT PRIMARY KEY,
    subject_name TEXT NOT NULL,
    request_type TEXT NOT NULL,
    submission_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL,
    dpo_assigned TEXT NOT NULL,
    action_log TEXT
);

-- Third-party risk register
CREATE TABLE IF NOT EXISTS vendors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    tier TEXT NOT NULL,
    data_shared TEXT NOT NULL,
    soc2_certified INTEGER NOT NULL,
    iso27001_certified INTEGER NOT NULL,
    dpa_signed INTEGER NOT NULL,
    sig_score INTEGER NOT NULL,
    last_assessed TEXT NOT NULL,
    status TEXT NOT NULL
);

-- AI inventory (ISO 42001 & EU AI Act)
CREATE TABLE IF NOT EXISTS ai_systems (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    purpose TEXT NOT NULL,
    model_type TEXT NOT NULL,
    eu_ai_act_tier TEXT NOT NULL,
    human_in_loop INTEGER NOT NULL,
    data_protection_measures TEXT NOT NULL,
    status TEXT NOT NULL,
    last_reviewed TEXT NOT NULL
);

-- Audit findings & corrective action plans
CREATE TABLE IF NOT EXISTS audit_findings (
    id TEXT PRIMARY KEY,
    audit_standard TEXT NOT NULL,
    control_id TEXT NOT NULL,
    finding_type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    corrective_action TEXT NOT NULL,
    owner TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL
);
