# Aegis GRC

Aegis GRC is a dashboard for managing security, privacy and AI compliance in one place. It covers ISO/IEC 27001:2022, ISO/IEC 27701:2025 and ISO/IEC 42001:2023, and runs automated checks that save tamper-evident evidence.

This is a portfolio prototype. Its documents and data describe a fictional company, CloudSphere Analytics.

[![A tour of the Aegis GRC dashboard](docs/media/dashboard-tour.gif)](docs/media/dashboard-tour.mp4)

**[Watch the one-minute tour in full HD](docs/media/dashboard-tour.mp4)** (no sound, captions on screen)

**Contents:** [Quickstart](#quickstart) · [How it works](#how-it-works) · [Dashboard](#dashboard) · [Automated checks](#automated-checks) · [Analyzing spreadsheets](#analyzing-spreadsheets) · [API](#api) · [Development](#development)

## Quickstart

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

1. Get the code:

   ```powershell
   git clone https://github.com/your-username/aegis-grc.git
   cd aegis-grc
   ```

2. Optional: load fictional records, so the risk, vendor, privacy, AI and findings pages aren't empty:

   ```powershell
   uv run python -m backend.db --with-samples
   ```

3. Start the server:

   ```powershell
   uv run python backend/server.py
   ```

4. Open **http://127.0.0.1:8000**.

The browser needs internet access, because the page loads Bootstrap, fonts and icons from public CDNs.

Without uv, `python backend/server.py` runs everything except Data Ingestion, which needs pandas and scikit-learn.

## How it works

1. **Track controls.** The ledger holds 93 ISO 27001 controls and 10 ISO 27701 clauses, each with an owner, evidence source and status.
2. **Collect evidence.** Automated checks test the project, update the matching controls, and save each result with a SHA-256 fingerprint.
3. **Measure risk.** Every control and risk is scored on a 5×5 matrix. A FAIR simulation of 10,000 years estimates yearly losses in dollars.
4. **Prove it.** Every change is written to an audit trail where each entry includes the hash of the one before, so edits can be detected.

## Dashboard

| View | What you can do |
|---|---|
| **Overview** | See key figures, control risk, the remediation queue, recent activity, evidence and the risk matrix |
| **Risk Register** | Review scored risks and log new ones |
| **FAIR Simulation** | Change the threat, control and loss inputs and see the effect on yearly losses |
| **Audit Findings** | Follow corrective actions and mark findings fixed |
| **ISO 27001:2022** | Filter controls by theme, search or risk score, and edit their notes and status |
| **ISO 27701:2025** | Review the privacy management clauses |
| **Applicability (SoA)** | Set whether each control applies, and why |
| **AI Governance** | Review AI systems and their EU AI Act risk tiers |
| **Privacy Hub** | Log data subject requests, track their 30-day deadlines, and review processing activities |
| **Vendor Risk** | Review supplier assessments |
| **Data Ingestion** | Upload a CSV of findings and get a suggested control, risk score and next step for each |

- **Export** in the top bar saves the control ledger (CSV), the SoA (Markdown) or the OSCAL catalogue (JSON).
- Processing activities, vendors, findings and AI systems have no entry form yet. Load the sample records or edit the database.

## Automated checks

Choose **Run checks** in the top bar, or open one control and choose **Check this control**.

| Check | What it tests | Controls |
|---|---|---|
| Repository | Leaked secrets, `.gitignore`, CI workflows, version control | A.8.4, A.8.25, A.8.28, A.8.32 |
| Infrastructure | Database integrity, audit trail hash chain, TLS defaults, a database backup from the last 7 days | A.5.33, A.8.13, A.8.15, A.8.24 |
| Terraform | Public ingress on sensitive ports, S3 encryption, `Environment` tags | A.5.9, A.5.23, A.8.9, A.8.20, A.8.24 |

- When several checks test the same control, the worst result counts.
- Controls marked `EXEMPT` are left alone.
- Changing a control's status rescores the risks linked to it.
- Each run saves a JSON file in `evidence/`. The Evidence Vault recomputes every fingerprint and flags files that no longer match.

The files in `terraform/` contain deliberate mistakes, so expect warnings from that check.

<details>
<summary><b>Back up the database</b> to clear the infrastructure warning</summary>

The check looks for a recent copy in `backend/backups/`. To make one:

```powershell
New-Item -ItemType Directory -Force backend/backups
```

```powershell
uv run python -c "import sqlite3, time; sqlite3.connect('backend/aegis_grc.db').execute('VACUUM INTO ?', (time.strftime('backend/backups/%Y%m%d-%H%M%S.db'),))"
```

</details>

## Analyzing spreadsheets

Upload a CSV in **Data Ingestion**, or use the command line:

```powershell
uv run python -m analyzer.assess_spreadsheet --input data/sample_audit_findings_upload.csv --output report.csv
```

| Column | Needed? | Notes |
|---|---|---|
| `Finding_Text`, `Description` or `Threat` | Yes | The text to classify |
| `Likelihood`, `Impact` | No | 1 to 5 |
| `CVSS_Base_Score` | No | Fills in a missing likelihood or impact |
| `Control_Status` | No | A finding without one is treated as failed |

Capital letters in column names don't matter.

A text classifier suggests the control, then fixed rules score the risk. **The classifier knows only 10 of the 93 controls, so review its suggestions before relying on them.**

| Test | Accuracy |
|---|---|
| Holdout set (50 findings) | 84.0% |
| 5-fold cross-validation (250 findings) | 81.6% |
| Separate CVE / CIS dataset (50 findings) | 50.0% |

Twelve findings in the separate dataset belong to controls the classifier was never trained on. See the [evaluation report](ml_engine/model_evaluation_report.md) for the full results, or run `uv run python -m ml_engine.train_model` to regenerate it.

## API

> The role header is a demo persona, not authentication. Keep the server on localhost.

<details>
<summary><b>Show all endpoints</b></summary>

Requests that change data need the headers `Content-Type: application/json` and `X-User-Role: Admin` (or `Control Owner`). Without a role, access is read-only.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/controls` | ISO 27001 and 27701 controls |
| PUT | `/api/controls/{id}` | Update status, notes, owner or frequency |
| GET | `/api/soa` | Statement of Applicability |
| PUT | `/api/soa/{id}` | Update applicability or justification |
| GET, POST | `/api/risks` | Risk register |
| GET, POST | `/api/privacy/dsar` | DSAR requests (due 30 days after submission) |
| GET | `/api/privacy/ropa` | Records of processing |
| GET | `/api/vendors` | Vendor register |
| GET | `/api/ai-governance` | AI systems and EU AI Act tiers |
| GET | `/api/findings` | Audit findings |
| PUT | `/api/findings/{id}` | Update a finding's status |
| GET | `/api/fair-simulation?tef=&strength=&loss=` | FAIR simulation |
| POST | `/api/checks/run` | Run checks: `{"target": "all"}` or `{"control_id": "A.8.20"}` |
| POST | `/api/analyze-spreadsheet` | Classify and score `{"rows": [...]}` |
| GET | `/api/evidence` | Evidence artifacts, newest first |
| GET | `/api/audit-trail` | Latest 50 audit trail entries |
| GET | `/api/ml-metrics` | Classifier evaluation results |
| GET | `/api/oscal` | OSCAL catalogue |
| GET | `/api/health` | Server status and version |

</details>

## Development

Run the tests. They use a temporary database and evidence folder, so they never touch your data:

```powershell
uv run python -m unittest discover -s tests -t .
```

| Setting (environment variable) | Default |
|---|---|
| `AEGIS_DB_PATH` | `backend/aegis_grc.db` |
| `AEGIS_EVIDENCE_DIR` | `evidence/` |

### Stack

| Layer | Choice |
|---|---|
| Backend | Python standard library |
| Database | SQLite |
| Classifier | scikit-learn (TF-IDF and LinearSVC) |
| Frontend | Plain JavaScript and Bootstrap 5.3, no build step |
| Design | Based on [Dashboard练习 (Community)](https://www.figma.com/design/sj8ionIytes6qgKEXgaBgL/) on Figma, with Phosphor Icons and the Oxygen font |

### Project structure

<details>
<summary><b>Show folders</b></summary>

```
AEGIS-main/
├── 00-company-profile/ … 11-research/   # ISMS documentation for the case-study company
├── dashboard/                  # Single-page app (index.html, styles.css, app.js, charts.js, motion.js, assets/)
├── backend/
│   ├── server.py               # HTTP server and API routes
│   ├── db.py                   # Database access, audit ledger, seeding
│   ├── schema.sql              # Table definitions
│   ├── sample_data.py          # Fictional demo records (opt-in)
│   ├── risk.py                 # 5×5 risk methodology
│   └── fair_engine.py          # FAIR Monte Carlo simulation
├── checks/                     # Automated checks and evidence collector
├── analyzer/                   # Spreadsheet risk & gap analyzer
├── ml_engine/                  # Finding classifier and its evaluation report
├── controls/                   # ISO 27001, 27701, 42001 and OSCAL catalogues
├── data/                       # Training and sample datasets
├── terraform/                  # Sample infrastructure with deliberate misconfigurations
├── evidence/                   # Evidence artifacts (generated)
├── docs/                       # Guides, references and the dashboard tour
└── tests/                      # Automated tests
```

</details>

### Further reading

- [Risk methodology](03-risk-management/risk-methodology.md)
- [Methodology and assumptions](docs/methodology-and-assumptions.md)
- [ISO 27701:2025 transition guide](docs/TRANSITION_GUIDE_ISO27701_2025.md)
- [References](docs/references.md)
- [Dashboard code guide](dashboard/README.md)

## License

MIT. See [LICENSE](LICENSE).
