# AEGIS GRC Interactive Dashboard Console

## Overview
The AEGIS GRC Dashboard is a responsive, web-based compliance visualization and management console. It shows data from the backend API:
- **`controls/`**: ISO/IEC 27001:2022 Annex A controls (93, in 4 themes) and ISO/IEC 27701:2025 clauses.
- **The SQLite database**: risk, privacy, vendor, AI and findings registers, plus the audit trail.
- **`ml_engine/` & `analyzer/`**: classification and risk scores for uploaded spreadsheets.

## Features
1. **Overview:** key figures, a chart of each control's inherent and residual risk, the remediation queue, latest activity, the evidence vault, and framework coverage.
2. **Risk matrix:** 5x5 Likelihood × Impact matrix of controls by inherent risk. Click a cell to filter the ledger.
3. **Control ledger:** filter and edit controls across Organizational (37), People (8), Physical (14), and Technological (34) themes.
4. **Data ingestion:** upload a CSV of findings to get a predicted control, risk scores, control gaps and a suggested next step.

## Files
| File | Purpose |
|---|---|
| `index.html` | Page structure and the 11 views |
| `styles.css` | Design tokens, layout, screen sizes |
| `app.js` | Data, navigation, rendering, forms, exports |
| `charts.js` | Sparklines, risk chart, loss histogram, tooltip |
| `motion.js` | Animation helpers; they respect the reduced-motion setting |
| `assets/` | Icons from the [Figma design](https://www.figma.com/design/sj8ionIytes6qgKEXgaBgL/) |

## Running the Dashboard
The dashboard connects seamlessly to the Python backend server:
```powershell
uv run python backend/server.py
```
Open `http://127.0.0.1:8000`. Opening `index.html` as a file does not work, because the page loads its data from the server.
