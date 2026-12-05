# Pharmaceutical Sales & Market Performance Reporting

End-to-end sales analytics for a fictional Indian pharma company, **Aurevia Pharma**:
synthetic sales and market-audit data → cleaned SQL star schema → growth, market-share and
competitor analysis → demand forecast → interactive dashboard → automated monthly report.

It answers three business questions:

1. **What is growing?** Products, therapy areas and regions by YoY growth, split into price vs volume.
2. **What has value?** Revenue concentration (Pareto), market share and a BCG growth-share matrix.
3. **What might work next?** Demand forecasts for existing products, and fast-growing molecule
   markets where Aurevia is under-represented.

> **Data note.** Real Indian pharma market data is licensed from research firms (e.g. IQVIA, AWACS),
> so this project uses a **synthetic dataset** modelled on that structure. All company and brand
> names are fictional; molecule names are real generic names. The generator is seeded, so every
> run produces the same numbers.

**Live dashboard:** _add your Streamlit Cloud link here_

![Executive summary](dashboard/screenshots/executive_summary.png)

---

## Pipeline

```
generate_data.py ──► data/raw/*.csv                    synthetic sales export (dirty) + market audit
       │
load_to_sql.py   ──► data/processed/pharma.db          cleaned star schema + 5 SQL views
       │
       ├── forecast.py       ──► forecast tables        seasonal naive vs SARIMA, 6-month holdout
       ├── analysis.py       ──► reports/analysis/      findings.md, 10 tables, 4 charts
       ├── monthly_report.py ──► reports/monthly/       Excel report with KPIs, alerts, charts
       └── app/streamlit_app.py                         5-tab interactive dashboard

run_all.py runs the five scripts in order; GitHub Actions runs it monthly.
```

| Stage | Script | Output |
| --- | --- | --- |
| 1. Data generation | `src/generate_data.py` | `data/raw/*.csv` |
| 2. Clean + load SQL | `src/load_to_sql.py`, `sql/schema.sql`, `sql/views.sql` | `data/processed/pharma.db`, `data_quality_log.txt` |
| 3. Analysis | `src/analysis.py`, `sql/analysis_queries.sql` | `reports/analysis/` |
| 4. Forecast | `src/forecast.py` | `forecast`, `forecast_accuracy` tables; `reports/forecast/` |
| 5. Dashboard | `app/streamlit_app.py` | Streamlit app (local or Streamlit Cloud) |
| 6. Monthly report | `src/monthly_report.py`, `sql/report_queries.sql` | `reports/monthly/Pharma_Performance_YYYY-MM.xlsx` |
| Automation | `.github/workflows/monthly_report.yml` | Report as a downloadable workflow artifact |

---

## Quick start (macOS / Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python run_all.py                       # all stages, ~15 seconds
streamlit run app/streamlit_app.py      # dashboard at http://localhost:8501
```

Windows: use `python` instead of `python3` and `.venv\Scripts\activate`.

---

## Key findings (2025, seed 42)

| Question | Finding |
| --- | --- |
| Growth | Revenue **₹192.5 cr**, **+13.9%** on 2024 (₹152.1 cr → ₹169.0 cr → ₹192.5 cr, 2023–2025); target achievement 97.1% |
| Fastest brands | Dapag-AV +40.9%, Sitag-AV +35.6%, Monte-AV +23.3% |
| Price vs volume | Metformin price cut: price per pack −5.4% net, units **+26.5%**, revenue +19.7% (volume effect ₹150 lakh, price effect −₹39 lakh) |
| Concentration | 9 of 19 brands make 80% of revenue; top brand Rosuv-AV ₹27.5 cr |
| Competition | Zenquil Generics' Atorvastatin generic (Jul 2024, West, 30% cheaper) cut Aurevia's West share from **36.5% to 27.2%** at the low (−5.8 pp on the year) |
| Opportunity | **Dapagliflozin, South**: market +32.9%, Aurevia share only 3.4%, ~5.4 lakh units held by competitors |

BCG matrix (growth cut-off = median molecule growth 4.7%; relative share > 1 = market leader):

| Quadrant | Molecules |
| --- | --- |
| Star | Montelukast, Rosuvastatin, Telmisartan, Amoxicillin + Clavulanate |
| Cash cow | Atorvastatin, Ondansetron, Pantoprazole, Paracetamol |
| Question mark | Dapagliflozin, Sitagliptin, Levocetirizine, Rabeprazole, Metformin, Aceclofenac + Paracetamol |
| Dog | Amlodipine, Glimepiride, Cefixime, Azithromycin, Diclofenac |

![BCG matrix](reports/analysis/bcg_matrix.png)
![Atorvastatin share, West](reports/analysis/share_trend.png)

### Forecast accuracy (last 6 months held out)

| Therapy area | Seasonal naive MAPE | SARIMA MAPE | Used |
| --- | --- | --- | --- |
| Anti-diabetic | 20.0% | 2.6% | SARIMA |
| Anti-infective | 3.6% | 2.2% | SARIMA |
| Cardiac | 6.6% | 1.5% | SARIMA |
| Gastro | 4.6% | 5.0% | Seasonal naive |
| Pain | 4.8% | 4.6% | SARIMA |
| Respiratory | 15.8% | 7.5% | SARIMA |

SARIMA beats the baseline in 5 of 6 therapy areas; where it doesn't (Gastro), the baseline is used.
Next 6 months (Jan–Jun 2026): ~80.8 lakh units, ~₹102 cr revenue.

![Forecast](reports/forecast/forecast.png)

---

## Dataset

| Item | Value |
| --- | --- |
| Period | Jan 2023 – Dec 2025 (36 months) |
| Companies | 5: Aurevia Pharma (own) + Kestrel Lifesciences, Orvane Pharma, Talmira Labs, Zenquil Generics |
| Molecules | 19 across 6 therapy areas (Cardiac, Anti-diabetic, Anti-infective, Gastro, Respiratory, Pain) |
| Products (SKUs) | 84: 26 Aurevia SKUs, 58 competitor SKUs |
| Geography | 4 zones → 16 states → 20 HQs |
| Own sales rows | 18,720 clean (18,814 raw, with injected errors) |
| Market audit rows | 59,850 |
| Units | Packs (strips) sold, stockist → chemist (secondary sales) |
| Revenue | INR, units × price to retailer for that month |

### Data-quality problems injected and fixed

| Problem | Count | Fix in `load_to_sql.py` |
| --- | --- | --- |
| HQ name variants (Bangalore, Bombay, Calcutta, New Delhi, PUNE, trailing spaces) | 186 rows | Trim, title-case, alias map |
| Exact duplicate rows | 94 | `drop_duplicates` |
| Negative units (sign-flip entry errors) | 12 | Set to missing |
| Missing units and revenue | 149 (161 after negatives) | Interpolate per SKU × HQ series; revenue = units × that month's price |

### Data model (star schema)

```
                dim_date ──┐
             dim_product ──┼──► fact_sales   (own SKU × HQ × month: units, revenue, target)
              dim_region ──┤
   dim_company ─► dim_product ──► fact_market (any company's SKU × HQ × month: units, value)
```

| View | Purpose |
| --- | --- |
| `vw_sales_monthly` | Own sales with all labels; base for analysis, dashboard and report |
| `vw_market_share` | Own share of units by molecule × zone × month |
| `vw_brand_yoy` | Brand revenue by year with YoY % (`LAG` window function) |
| `vw_molecule_bcg` | Market growth %, own share %, relative share per molecule |
| `vw_opportunity_gaps` | Molecule × zone market growth and own share |

---

## Deployment

### Dashboard on Streamlit Community Cloud

1. Push this repository to GitHub (public).
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, click **Create app**.
3. Repository = this repo, branch = `main`, main file path = `app/streamlit_app.py`.
4. Deploy. The app reads the committed `data/processed/pharma.db`, so commit it after `python run_all.py`.

### Monthly report on GitHub Actions

`.github/workflows/monthly_report.yml` runs `run_all.py` at 03:30 UTC on the 2nd of every month and
uploads the Excel report as an artifact (Actions tab → latest run → Artifacts). Trigger it any time
with **Run workflow**. In production, the `generate` step would be replaced by a new monthly data extract.

---

## Repository layout

```
pharma-sales-analytics/
├── .github/workflows/monthly_report.yml
├── app/streamlit_app.py
├── dashboard/screenshots/
├── data/
│   ├── raw/                  generated CSVs (sales export is deliberately dirty)
│   └── processed/            pharma.db, clean table CSVs, data_quality_log.txt
├── reports/
│   ├── analysis/             findings.md, CSV tables, charts
│   ├── forecast/             forecast.csv, forecast_accuracy.csv, forecast.png
│   └── monthly/              Pharma_Performance_YYYY-MM.xlsx
├── sql/
│   ├── schema.sql            tables, keys, constraints, indexes
│   ├── views.sql             5 reusable views
│   ├── analysis_queries.sql  10 named analysis queries
│   └── report_queries.sql    8 named report queries
├── src/
│   ├── db.py                 shared DB helpers
│   ├── generate_data.py
│   ├── load_to_sql.py
│   ├── analysis.py
│   ├── forecast.py
│   └── monthly_report.py
├── run_all.py
└── requirements.txt
```

## Tech stack

Python (NumPy, Pandas), SQLite + SQL (CTEs, window functions, views), statsmodels (SARIMA),
Matplotlib, Plotly, Streamlit, openpyxl, GitHub Actions.

## Limitations

- Synthetic data: findings demonstrate the method, not a real market.
- 36 monthly points is short for SARIMA; model orders are kept small and validated on a holdout.
- Secondary sales only; primary (company → stockist) sales are not modelled.
