"""
Stage 6 - automated monthly performance report (Excel).

Builds reports/monthly/Pharma_Performance_YYYY-MM.xlsx with:
    Summary      headline KPIs + alerts + two charts
    Brands       revenue vs last year, target achievement
    Regions      zones and HQs
    Competition  share change by molecule x zone (pp vs last year)
    Forecast     next 6 months, if forecast.py has run

Alert rules (edit THRESHOLDS to change):
    - own share down more than 2 pp vs same month last year (molecule x zone)
    - brand revenue down more than 5% vs same month last year
    - zone target achievement below 95%
    - HQ target achievement below 90%

Usage
    python src/monthly_report.py                  # latest month in the data
    python src/monthly_report.py --month 2025-06
"""
from __future__ import annotations

import argparse
import logging

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from db import ROOT, named_queries, query

OUT = ROOT / "reports" / "monthly"
THRESHOLDS = dict(share_drop_pp=-2.0, brand_yoy_pct=-5.0, zone_ach_pct=95.0, hq_ach_pct=90.0)
log = logging.getLogger("monthly_report")


def months(month: str) -> dict[str, str]:
    m = pd.Timestamp(month)
    f = lambda d: d.strftime("%Y-%m-%d")  # noqa: E731
    return dict(month=f(m), ly=f(m - pd.DateOffset(years=1)), pm=f(m - pd.DateOffset(months=1)),
                ytd_start=f(m.replace(month=1)), ly_ytd_start=f((m - pd.DateOffset(years=1)).replace(month=1)))


def pick(sql: str, p: dict) -> dict:
    """Pass only the parameters a query actually uses."""
    return {k: v for k, v in p.items() if f":{k}" in sql}


def build(month: str | None) -> str:
    q = named_queries("report_queries.sql")
    month = month or query("SELECT MAX(month_start) AS m FROM dim_date").m[0]
    p = months(month)
    run = lambda name: query(q[name], pick(q[name], p))  # noqa: E731
    label = pd.Timestamp(p["month"]).strftime("%b %Y")
    log.info("building report for %s", label)

    k = run("kpi_month").set_index("month_start")
    ytd = run("kpi_ytd").set_index("period").revenue_inr
    sh = run("share_month").set_index("month_start").share
    brands, zones, hqs, shares = run("brands"), run("zones"), run("hqs"), run("share_changes")
    trend = run("trend_24m").sort_values("month_start")

    cur, ly = k.loc[p["month"]], k.loc[p["ly"]] if p["ly"] in k.index else None
    summary = pd.DataFrame([
        ("Revenue (₹ crore)", cur.revenue_inr / 1e7, ly.revenue_inr / 1e7 if ly is not None else None),
        ("Units (packs)", cur.units, ly.units if ly is not None else None),
        ("Target achievement %", cur.target_achievement_pct, ly.target_achievement_pct if ly is not None else None),
        ("Market share % (units)", 100 * sh.get(p["month"]), 100 * sh[p["ly"]] if p["ly"] in sh else None),
        ("YTD revenue (₹ crore)", ytd.get("cy", 0) / 1e7, ytd.get("ly", 0) / 1e7 or None),
    ], columns=["KPI", label, "Same month last year"])
    summary["Change"] = summary[label] - summary["Same month last year"]
    summary.loc[summary.KPI.str.contains("Revenue|Units|YTD"), "Change"] = (
        100 * (summary[label] / summary["Same month last year"] - 1))
    summary["Change unit"] = ["% YoY", "% YoY", "pp", "pp", "% YoY"]

    alerts = []
    for r in shares[shares.change_pp < THRESHOLDS["share_drop_pp"]].itertuples():
        alerts.append(("Share loss", f"{r.molecule} / {r.zone}", f"{r.share_ly_pct}% → {r.share_pct}% ({r.change_pp:+.1f} pp)"))
    for r in brands[brands.yoy_pct < THRESHOLDS["brand_yoy_pct"]].itertuples():
        alerts.append(("Brand decline", r.brand, f"revenue {r.yoy_pct:+.1f}% vs same month last year"))
    for r in zones[zones.target_achievement_pct < THRESHOLDS["zone_ach_pct"]].itertuples():
        alerts.append(("Zone below target", r.zone, f"achievement {r.target_achievement_pct}%"))
    for r in hqs[hqs.target_achievement_pct < THRESHOLDS["hq_ach_pct"]].itertuples():
        alerts.append(("HQ below target", f"{r.hq} ({r.zone})", f"achievement {r.target_achievement_pct}%"))
    alerts = pd.DataFrame(alerts or [("None", "-", "no thresholds breached")], columns=["Alert", "Where", "Detail"])

    # charts
    OUT.mkdir(parents=True, exist_ok=True)
    c1, c2 = OUT / "_trend.png", OUT / "_zones.png"
    fig, ax = plt.subplots(figsize=(7, 3))
    ax.plot(pd.to_datetime(trend.month_start), trend.revenue_inr / 1e7, marker="o", ms=3, color="#264653")
    ax.set_title("Monthly revenue, last 24 months (₹ crore)", fontsize=10)
    ax.tick_params(labelsize=8)
    fig.tight_layout(); fig.savefig(c1, dpi=110); plt.close(fig)
    fig, ax = plt.subplots(figsize=(5, 3))
    ax.bar(zones.zone, zones.target_achievement_pct, color="#2a9d8f")
    ax.axhline(100, color="grey", ls="--", lw=1)
    ax.set_ylim(min(80, zones.target_achievement_pct.min() - 5), 110)
    ax.set_title(f"Target achievement by zone, {label} (%)", fontsize=10)
    ax.tick_params(labelsize=8)
    fig.tight_layout(); fig.savefig(c2, dpi=110); plt.close(fig)

    for df, cols in [(brands, ["revenue_inr", "revenue_ly_inr"]), (zones, ["revenue_inr"]), (hqs, ["revenue_inr"])]:
        for c in cols:
            df[c.replace("_inr", "_lakh")] = (df.pop(c) / 1e5).round(2)

    has_fc = not query("SELECT name FROM sqlite_master WHERE name = 'forecast'").empty
    fc = query("SELECT therapy_area, month_start, units_forecast, units_lo80, units_hi80, "
               "ROUND(revenue_forecast_inr/1e5, 2) AS revenue_forecast_lakh, model FROM forecast") if has_fc else None

    path = OUT / f"Pharma_Performance_{pd.Timestamp(p['month']).strftime('%Y-%m')}.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        summary.round(2).to_excel(xw, sheet_name="Summary", index=False, startrow=2)
        alerts.to_excel(xw, sheet_name="Summary", index=False, startrow=len(summary) + 7)
        brands.to_excel(xw, sheet_name="Brands", index=False)
        zones.to_excel(xw, sheet_name="Regions", index=False)
        hqs.to_excel(xw, sheet_name="Regions", index=False, startrow=len(zones) + 3)
        shares.to_excel(xw, sheet_name="Competition", index=False)
        if fc is not None:
            fc.to_excel(xw, sheet_name="Forecast", index=False)

        wb = xw.book
        ws = wb["Summary"]
        ws["A1"] = f"Aurevia Pharma - monthly performance report, {label}"
        ws["A1"].font = Font(bold=True, size=14)
        ws.cell(row=len(summary) + 7, column=1, value=f"Alerts ({0 if alerts.Alert[0] == 'None' else len(alerts)})").font = Font(bold=True)
        ws.add_image(XLImage(c1), "G3")
        ws.add_image(XLImage(c2), "G20")
        # header rows = where pandas wrote column names (1-based)
        header_rows = {"Summary": [3, len(summary) + 8], "Regions": [1, len(zones) + 4]}
        fill = PatternFill("solid", fgColor="264653")
        for sheet in wb.worksheets:
            for r in header_rows.get(sheet.title, [1]):
                for cell in sheet[r]:
                    if cell.value is not None:
                        cell.fill, cell.font = fill, Font(bold=True, color="FFFFFF")
            for i, col in enumerate(sheet.iter_cols(min_row=2), 1):
                width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
                sheet.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 45)
    c1.unlink(); c2.unlink()

    n = 0 if alerts.Alert[0] == "None" else len(alerts)
    log.info("revenue %s: ₹%.2f cr | alerts: %d", label, cur.revenue_inr / 1e7, n)
    log.info("wrote %s", path.relative_to(ROOT))
    return str(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", help="YYYY-MM (default: latest month in the data)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    build(f"{args.month}-01" if args.month else None)


if __name__ == "__main__":
    main()
