"""
Stage 5 - Streamlit dashboard for Aurevia Pharma sales and market performance.

Reads data/processed/pharma.db (built by load_to_sql.py + forecast.py).

Run locally:   streamlit run app/streamlit_app.py
Deploy:        Streamlit Community Cloud, main file = app/streamlit_app.py
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DB = Path(__file__).resolve().parents[1] / "data" / "processed" / "pharma.db"
OWN = "Aurevia Pharma"
QUAD_COLOURS = {"Star": "#2a9d8f", "Cash cow": "#264653", "Question mark": "#e9c46a", "Dog": "#a0a0a0"}

st.set_page_config(page_title="Pharma Sales & Market Performance", layout="wide")


@st.cache_data
def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    with sqlite3.connect(DB) as con:
        return pd.read_sql_query(sql, con, params=params)


def crore(x: float) -> str:
    return f"₹{x / 1e7:,.1f} cr"


def in_clause(values: list[str]) -> str:
    return ",".join("?" * len(values))


if not DB.exists():
    st.error("Database not found. Run `python src/load_to_sql.py` and `python src/forecast.py` first.")
    st.stop()

# ---------------------------------------------------------------- filters
years = q("SELECT DISTINCT year FROM dim_date ORDER BY year").year.tolist()
zones = q("SELECT DISTINCT zone FROM dim_region ORDER BY zone").zone.tolist()
areas = q("SELECT DISTINCT therapy_area FROM dim_product ORDER BY therapy_area").therapy_area.tolist()

st.sidebar.title("Filters")
year = st.sidebar.selectbox("Year", years[::-1], index=0)
sel_zones = st.sidebar.multiselect("Zone", zones, default=zones)
sel_areas = st.sidebar.multiselect("Therapy area", areas, default=areas)
st.sidebar.caption("Synthetic data modelled on Indian pharma market structure. All company and brand names are fictional.")
if not sel_zones or not sel_areas:
    st.warning("Select at least one zone and one therapy area.")
    st.stop()

filt = f"zone IN ({in_clause(sel_zones)}) AND therapy_area IN ({in_clause(sel_areas)})"
fparams = tuple(sel_zones) + tuple(sel_areas)

sales = q(f"SELECT * FROM vw_sales_monthly WHERE {filt}", fparams)
sales["month_start"] = pd.to_datetime(sales.month_start)
cy, py = sales[sales.year == year], sales[sales.year == year - 1]

st.title("Pharmaceutical Sales & Market Performance")
st.caption(f"Aurevia Pharma · {year} · zones: {', '.join(sel_zones)} · {len(sel_areas)} therapy areas")

tab_exec, tab_prod, tab_reg, tab_comp, tab_fc = st.tabs(
    ["Executive summary", "Products", "Regions", "Competition", "Forecast"])

# ---------------------------------------------------------------- executive
with tab_exec:
    rev_cy, rev_py = cy.revenue_inr.sum(), py.revenue_inr.sum()
    units_cy, units_py = cy.units.sum(), py.units.sum()
    ach = 100 * units_cy / cy.target_units.sum()
    share = q(f"""SELECT SUM(own_units) AS own, SUM(market_units) AS mkt, substr(month_start,1,4) AS y
                  FROM vw_market_share WHERE {filt} GROUP BY y""", fparams).set_index("y")
    sh_cy = 100 * share.own.get(str(year), 0) / share.mkt.get(str(year), 1)
    sh_py = 100 * share.own.get(str(year - 1), 0) / share.mkt.get(str(year - 1), 1) if str(year - 1) in share.index else None

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Revenue", crore(rev_cy), f"{100 * (rev_cy / rev_py - 1):+.1f}% YoY" if rev_py else None)
    c2.metric("Units (packs)", f"{units_cy / 1e6:,.2f} M", f"{100 * (units_cy / units_py - 1):+.1f}% YoY" if units_py else None)
    c3.metric("Market share (units)", f"{sh_cy:.1f}%", f"{sh_cy - sh_py:+.1f} pp" if sh_py is not None else None)
    c4.metric("Target achievement", f"{ach:.1f}%")

    monthly = sales.groupby(["month_start", "therapy_area"], as_index=False).revenue_inr.sum()
    monthly["revenue_cr"] = monthly.revenue_inr / 1e7
    fig = px.area(monthly, x="month_start", y="revenue_cr", color="therapy_area",
                  labels={"month_start": "", "revenue_cr": "Revenue (₹ crore)", "therapy_area": "Therapy area"},
                  title="Monthly revenue by therapy area")
    st.plotly_chart(fig, width="stretch")

    top = (cy.groupby("brand", as_index=False).revenue_inr.sum().nlargest(5, "revenue_inr")
             .assign(revenue_cr=lambda d: d.revenue_inr / 1e7))
    fig = px.bar(top.sort_values("revenue_cr"), x="revenue_cr", y="brand", orientation="h",
                 labels={"revenue_cr": "Revenue (₹ crore)", "brand": ""}, title=f"Top 5 brands, {year}")
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------- products
with tab_prod:
    b_cy = cy.groupby(["brand", "molecule", "therapy_area"]).agg(revenue=("revenue_inr", "sum"), units=("units", "sum"),
                                                                 target=("target_units", "sum"))
    b_py = py.groupby("brand").agg(revenue_py=("revenue_inr", "sum"), units_py=("units", "sum"))
    b = b_cy.join(b_py, on="brand").reset_index()
    b["Revenue (₹ cr)"] = b.revenue / 1e7
    b["Revenue YoY %"] = 100 * (b.revenue / b.revenue_py - 1)
    b["Units YoY %"] = 100 * (b.units / b.units_py - 1)
    b["Price/pack change %"] = 100 * ((b.revenue / b.units) / (b.revenue_py / b.units_py) - 1)
    b["Target ach. %"] = 100 * b.units / b.target
    b = b.sort_values("Revenue (₹ cr)", ascending=False)
    st.subheader(f"Brand performance, {year}")
    st.dataframe(b[["brand", "molecule", "therapy_area", "Revenue (₹ cr)", "Revenue YoY %", "Units YoY %",
                    "Price/pack change %", "Target ach. %"]].round(1),
                 hide_index=True, width="stretch")
    st.caption("Revenue YoY ≈ units YoY + price change: tells you whether a brand grew by selling more or charging more.")

    b["cum_share"] = 100 * b.revenue.cumsum() / b.revenue.sum()
    fig = go.Figure()
    fig.add_bar(x=b.brand, y=b["Revenue (₹ cr)"], name="Revenue (₹ cr)", marker_color="#264653")
    fig.add_scatter(x=b.brand, y=b.cum_share, name="Cumulative share %", yaxis="y2", mode="lines+markers",
                    marker_color="#e76f51")
    fig.update_layout(title="Pareto: revenue concentration", yaxis_title="Revenue (₹ crore)",
                      yaxis2=dict(title="Cumulative %", overlaying="y", side="right", range=[0, 105]),
                      legend=dict(orientation="h", y=-0.3))
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------- regions
with tab_reg:
    z = cy.groupby("zone").agg(revenue=("revenue_inr", "sum"), units=("units", "sum"), target=("target_units", "sum"))
    z_py = py.groupby("zone").revenue_inr.sum().rename("revenue_py")
    z = z.join(z_py)
    z["Revenue (₹ cr)"] = z.revenue / 1e7
    z["YoY %"] = 100 * (z.revenue / z.revenue_py - 1)
    z["Target ach. %"] = 100 * z.units / z.target
    c1, c2 = st.columns(2)
    c1.plotly_chart(px.bar(z.reset_index(), x="zone", y="Revenue (₹ cr)", text_auto=".1f",
                           title=f"Revenue by zone, {year}"), width="stretch")
    fig = px.bar(z.reset_index(), x="zone", y="Target ach. %", text_auto=".1f", title="Target achievement by zone")
    fig.add_hline(y=100, line_dash="dash", line_color="grey")
    c2.plotly_chart(fig, width="stretch")

    h = cy.groupby(["zone", "state", "hq"]).agg(revenue=("revenue_inr", "sum"), units=("units", "sum"),
                                                target=("target_units", "sum")).reset_index()
    h["Revenue (₹ cr)"] = h.revenue / 1e7
    h["Target ach. %"] = 100 * h.units / h.target
    st.subheader("HQ drill-down")
    st.dataframe(h[["zone", "state", "hq", "Revenue (₹ cr)", "Target ach. %"]].sort_values("Target ach. %").round(1),
                 hide_index=True, width="stretch")

# ---------------------------------------------------------------- competition
with tab_comp:
    molecules = q("SELECT DISTINCT molecule FROM dim_product ORDER BY molecule").molecule.tolist()
    c1, c2 = st.columns(2)
    mol = c1.selectbox("Molecule", molecules, index=molecules.index("Atorvastatin"))
    zsel = c2.selectbox("Zone", ["All"] + zones, index=(["All"] + zones).index("West"))
    zf, zp = ("AND r.zone = ?", (zsel,)) if zsel != "All" else ("", ())
    tr = q(f"""SELECT d.month_start, c.company_name, SUM(m.units) AS units
               FROM fact_market m
               JOIN dim_product p ON p.product_key = m.product_key
               JOIN dim_company c ON c.company_key = p.company_key
               JOIN dim_region  r ON r.region_key  = m.region_key
               JOIN dim_date    d ON d.date_key    = m.date_key
               WHERE p.molecule = ? {zf}
               GROUP BY d.month_start, c.company_name""", (mol,) + zp)
    tr["share %"] = 100 * tr.units / tr.groupby("month_start").units.transform("sum")
    fig = px.line(tr, x="month_start", y="share %", color="company_name",
                  title=f"{mol}: share of units by company ({zsel})",
                  labels={"month_start": "", "company_name": "Company"})
    fig.for_each_trace(lambda t: t.update(line_width=4) if t.name == OWN else None)
    st.plotly_chart(fig, width="stretch")

    bcg = q("SELECT * FROM vw_molecule_bcg")
    cut = bcg.market_growth_pct.median()
    bcg["quadrant"] = [("Star" if rs > 1 else "Question mark") if g >= cut else ("Cash cow" if rs > 1 else "Dog")
                       for g, rs in zip(bcg.market_growth_pct, bcg.relative_share)]
    own_rev = q("SELECT molecule, SUM(revenue_inr)/1e7 AS revenue_cr FROM vw_sales_monthly "
                "WHERE year = (SELECT MAX(year) FROM dim_date) GROUP BY molecule")
    bcg = bcg.merge(own_rev, on="molecule")
    fig = px.scatter(bcg, x="relative_share", y="market_growth_pct", size="revenue_cr", color="quadrant",
                     text="molecule", log_x=True, color_discrete_map=QUAD_COLOURS, size_max=45,
                     labels={"relative_share": "Relative share (own ÷ largest competitor, log)",
                             "market_growth_pct": "Market growth %", "quadrant": "Quadrant"},
                     title=f"BCG growth-share matrix, latest year (cut-off = median growth {cut:.1f}%)")
    fig.update_traces(textposition="top center", textfont_size=10)
    fig.add_vline(x=1, line_dash="dash", line_color="grey")
    fig.add_hline(y=cut, line_dash="dash", line_color="grey")
    fig.update_layout(height=560)
    st.plotly_chart(fig, width="stretch")

    gaps = q("SELECT * FROM vw_opportunity_gaps WHERE market_growth_pct > 10 AND own_share_pct < 12 "
             "ORDER BY units_held_by_competitors DESC")
    st.subheader("Opportunity gaps: market growth > 10% and own share < 12%")
    st.dataframe(gaps, hide_index=True, width="stretch")

# ---------------------------------------------------------------- forecast
with tab_fc:
    has_fc = q("SELECT name FROM sqlite_master WHERE name = 'forecast'")
    if has_fc.empty:
        st.info("No forecast yet. Run `python src/forecast.py`.")
    else:
        acc = q("SELECT * FROM forecast_accuracy")
        fc = q("SELECT * FROM forecast")
        area = st.selectbox("Therapy area", sorted(fc.therapy_area.unique()))
        hist = q("SELECT month_start, SUM(units) AS units FROM vw_sales_monthly WHERE therapy_area = ? "
                 "GROUP BY month_start", (area,))
        f = fc[fc.therapy_area == area]
        fig = go.Figure()
        fig.add_scatter(x=hist.month_start, y=hist.units, name="Actual", line_color="#264653")
        if f.units_lo80.notna().all():
            fig.add_scatter(x=pd.concat([f.month_start, f.month_start[::-1]]),
                            y=pd.concat([f.units_hi80, f.units_lo80[::-1]]),
                            fill="toself", fillcolor="rgba(231,111,81,0.2)", line_color="rgba(0,0,0,0)",
                            name="80% interval")
        fig.add_scatter(x=f.month_start, y=f.units_forecast, name="Forecast", line_color="#e76f51")
        fig.update_layout(title=f"{area}: monthly units, actual and 6-month forecast (all zones)",
                          yaxis_title="Units (packs)")
        st.plotly_chart(fig, width="stretch")

        c1, c2 = st.columns(2)
        c1.subheader("Holdout accuracy (last 6 months)")
        c1.dataframe(acc.rename(columns={"mape_seasonal_naive": "MAPE naive %", "mape_sarima": "MAPE SARIMA %"}),
                     hide_index=True, width="stretch")
        tot = fc.groupby("month_start", as_index=False)[["units_forecast", "revenue_forecast_inr"]].sum()
        tot["revenue_forecast_cr"] = (tot.revenue_forecast_inr / 1e7).round(2)
        c2.subheader("Next 6 months, all therapy areas")
        c2.dataframe(tot[["month_start", "units_forecast", "revenue_forecast_cr"]], hide_index=True,
                     width="stretch")
        st.caption("MAPE = mean absolute percentage error on the 6 held-out months. The model with the lower MAPE "
                   "is used for each therapy area. Forecasts cover all zones; filters above do not apply here.")
