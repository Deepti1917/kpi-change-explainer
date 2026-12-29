# Why Did the Number Change?

**A retail KPI variance explainer in which code does the arithmetic and AI does the storytelling.**

SQL and Python calculate every figure. An AI model, served through Groq, only puts the findings into plain English. Compare two periods, explore ranked drivers in interactive charts, inspect the underlying SQL and math, and read a concise four-line explanation checked against the calculated data.

## Live Demo

**Application:** https://kpi-change-explainer.onrender.com
**Health check:** https://kpi-change-explainer.onrender.com/api/health

To try it, open the application, click **Try sample data**, choose a business segment and 5–8 KPIs, then click **Explain change**.

> **Note:** On Render's free tier, the app sleeps after about 15 minutes of inactivity. The first visit after a pause may take 30–50 seconds while it wakes.

## Contents

- [Overview](#overview)
- [Why It Matters](#why-it-matters)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
- [Usage](#usage)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Deployment](#deployment-render)
- [Troubleshooting](#troubleshooting)

## Overview

Business teams routinely ask, *"Why did revenue change from last month to this month?"* This app automates that variance analysis in three stages:

| Stage | Endpoint | What happens |
|---|---|---|
| 1. Validate | `POST /api/validate` | Checks the retail segment, confirms that 5–8 KPIs are selected, and verifies that both CSVs are non-empty with identical columns (or loads the built-in sample pair). |
| 2. Analyze | `POST /api/analyze` | Calculates KPIs through `KPI_REGISTRY`, builds waterfall bridges or segment bar charts with Plotly, and loads the preview SQL query. |
| 3. Narrate | `POST /api/narrate` | Sends only number-free summary facts to Groq, then assembles and verifies the explanation. |

In the narration stage, Python supplies the `Result:` and `Formula:` lines itself. An AI reply containing digits or malformed JSON is rejected and retried once. If the retry also fails, a template takes over. The model is called with `GROQ_MODEL=auto`, a temperature of `0.2`, and JSON mode.

## Why It Matters

- **Clear division of labor.** Language models can miscalculate, especially when aggregating large datasets. Here, SQL and Python own the numbers, while the AI supplies only the words.
- **Auditable results.** Each waterfall bridge reports a `residual` (`total_change − sum(driver impacts)`), so you can see whether the drivers fully account for the movement from Period A to Period B.
- **Honest visuals.** Additive and multiplicative KPIs receive waterfall charts. Percentage and rate KPIs receive segment delta bar charts, avoiding misleading waterfalls.
- **Privacy by design.** Raw CSV rows are never sent to the language model, secrets in `.env` stay on the server, and custom KPIs are evaluated without `eval()`.
- **Graceful fallback.** The app still works without an API key, using a verified Python template.

## Features

- **Four retail segments:** D2C Retail, Fashion, Makeup, and Skincare.
- **Built-in KPI library:** Net Revenue, Gross Sales, Orders, Units Sold, AOV, ASP, UPT, Discount %, Return Rate, Gross Margin %, Returning Customer Share, Full-Price Share, Hero SKU Share, Bundle Attachment Rate, Conversion Rate, GMV, NSV, and EBITDA.
- **Exact driver bridges:**
  - Net Revenue
  - GMV and NSV using LMDI (Logarithmic Mean Divisia Index), with an `Orders × Basket Size` fallback when `visits_mn` is missing
  - EBITDA
- **Safe custom KPIs:** Defined in YAML and handled by `src/custom_kpis.py`.
- **Four-line response card:** The question, `How:`, `Result:` (with Indian `₹` digit grouping and three-decimal UPT), and `Formula:`.
- **Inspect SQL & Math:** A drawer with the comparison table, ranked drivers, residual, and SQL query.
- **Sample data:** A one-click synthetic dataset comparing September and October 2026, also available as a `.zip` download.
- **Alternative interface:** A Streamlit app (`app.py`) that shares the same `src/` engine.

## Tech Stack

| Layer | Technologies |
|---|---|
| Backend | Python, Flask, Gunicorn |
| Data and SQL | pandas, NumPy, SQLite, PyYAML |
| Visualization | Plotly |
| AI narration | Groq API via an OpenAI-compatible client |
| Frontend | HTML, CSS, vanilla JavaScript (Newsreader and DM Sans fonts) |
| Alternative UI | Streamlit |
| Testing | pytest |

## Getting Started

### Prerequisites

- Python 3.10 or newer (tested on 3.12)
- `pip` and Git
- A Groq API key (optional)

### Installation

1. Clone the repository and enter the project folder:

   ```bash
   git clone https://github.com/Deepti1917/kpi-change-explainer.git
   cd kpi-change-explainer/why-did-it-change
   ```

2. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   source .venv/bin/activate      # macOS / Linux
   .venv\Scripts\activate         # Windows
   ```

3. Install the dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env`, then add your settings:

   ```env
   GROQ_API_KEY=your_api_key_here
   GROQ_MODEL=auto
   ```

5. Start the app:

   ```bash
   python server.py
   ```

   Then open <http://127.0.0.1:5000>. To use the Streamlit interface instead, run `streamlit run app.py`.

## Usage

1. Pick a business segment.
2. Select **5 to 8 KPIs**.
3. Click **Try sample data**, or upload **Period A** (earlier) and **Period B** (later) CSVs with matching headers.
4. Click **Explain change**.
5. Switch between KPI tabs, check the verification badge (for example, `Verified: 4/4 numbers match source data`), and open **Inspect SQL & Math** to audit the result.

### Expected CSV Columns

```text
order_id, order_date, customer_id, customer_type, brand_vertical,
category, sku, channel, list_price, unit_cost, discount_amt,
quantity, is_bundle, is_returned, return_reason
```

## Project Structure

```text
why-did-it-change/
├── server.py               # Flask application
├── app.py                  # Streamlit interface
├── requirements.txt
├── .env.example
├── DECISIONS.md
├── data/                   # Sample CSVs and source notes
│   ├── fashion_sale_sample.csv
│   ├── nykaa_quarterly.csv
│   └── nykaa_sources.md
├── sql/
│   └── kpi_queries.sql
├── src/
│   ├── kpi_engine.py
│   ├── decomposer.py
│   ├── custom_kpis.py
│   ├── validator.py
│   ├── db.py
│   ├── charts.py
│   ├── narrator.py
│   └── generate_data.py
├── templates/
│   └── index.html
├── static/                 # Stylesheets, scripts, and cursors
└── tests/
```

## Testing

```bash
python -m pytest -q
```

Expected result: **32 passed, 0 failed**.

| File | Tests | Coverage |
|---|---:|---|
| `test_part1.py` | 6 | Validation and quarterly SQL |
| `test_part2.py` | 5 | LMDI and EBITDA reconciliation, plus fallbacks |
| `test_part3.py` | 5 | Synthetic data schema, three planted scenarios, and the Net Revenue bridge |
| `test_part4.py` | 4 | KPI column filtering, chart routing, and safe custom YAML KPIs |
| `test_part5.py` | 9 | AI guardrails, verification, retry and fallback, model discovery, and formatting |
| `test_f5_flask.py` | 3 | Zip download, minimum KPI check, and the full Flask API flow |

The test suite runs offline with a mocked Groq client. Validation, residual checks, and the verification badge also run live on files uploaded through the browser.

## Deployment (Render)

| Setting | Value |
|---|---|
| Root Directory | `why-did-it-change` |
| Region | Singapore (Southeast Asia) |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn server:app --bind 0.0.0.0:$PORT --workers 1 --threads 4` |
| Environment Variables | `GROQ_API_KEY`, `GROQ_MODEL=auto` |

> **Keep a single worker.** Session data is held in memory (`_SESSIONS`), so every API call must reach the same process.

## Troubleshooting

| Problem | Solution |
|---|---|
| Session expired | Run **Explain change** again, and confirm that Gunicorn uses `--workers 1 --threads 4`. |
| Column mismatch error | Ensure Period A and Period B have identical column names in the same order. |
| Template fallback badge | Check `GROQ_API_KEY` in `.env` or in Render's environment variables, and keep `GROQ_MODEL=auto`. |
| Old interface or output appears | Stop any stale `server.py` processes, then hard-refresh (`Ctrl+Shift+R`). |
| Slow first load on Render | This is normal on the free tier and usually takes 30–50 seconds. |
| Charts not showing | Check access to the Plotly CDN. The numbers remain available under **Inspect SQL & Math**. |
