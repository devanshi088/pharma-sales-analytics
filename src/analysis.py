"""
Stage 3 - analysis: turn the database into findings.

Runs the named queries in sql/analysis_queries.sql, adds the calculations that
are clearer in Pandas than SQL (price-volume split, BCG quadrants), and writes:

    reports/analysis/*.csv       one table per question
    reports/analysis/*.png       charts
    reports/analysis/findings.md the headline findings with numbers

Usage
    python src/analysis.py               # latest full year in the data
    python src/analysis.py --year 2024
"""
from __future__ import annotations

import argparse

import matplotlib

matplotlib.use("Agg")                       # draw to files, no window needed
import matplotlib.pyplot as plt
import matplotlib.ticker  # noqa: F401
import numpy as np
import pandas as pd

from db import ROOT, named_queries, query

OUT = ROOT / "reports" / "analysis"
QUADRANT_COLOURS = {"Star": "#2a9d8f", "Cash cow": "#264653", "Question mark": "#e9c46a", "Dog": "#b0b0b0"}


def price_volume(df: pd.DataFrame) -> pd.DataFrame:
    """Split revenue change into volume effect + price effect (sums exactly to the change)."""
    df = df.copy()
    df["revenue_change"] = df.revenue_cy - df.revenue_py
    df["volume_effect"] = (df.units_cy - df.units_py) * df.price_py
    df["price_effect"] = (df.price_cy - df.price_py) * df.units_cy
    df["units_growth_pct"] = 100 * (df.units_cy / df.units_py - 1)
    df["price_change_pct"] = 100 * (df.price_cy / df.price_py - 1)
    df["revenue_growth_pct"] = 100 * (df.revenue_cy / df.revenue_py - 1)
    cols = ["brand", "molecule", "revenue_growth_pct", "units_growth_pct", "price_change_pct",
            "revenue_change", "volume_effect", "price_effect"]
    return df[cols].sort_values("revenue_growth_pct", ascending=False).round(2)


def classify_bcg(df: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Quadrant by median market growth (high/low) and relative share (>1 = leader)."""
    cut = float(df.market_growth_pct.median())
    high = df.market_growth_pct >= cut
    lead = df.relative_share > 1
    df = df.assign(quadrant=np.select([high & lead, high & ~lead, ~high & lead],
                                      ["Star", "Question mark", "Cash cow"], "Dog"))
    return df.sort_values(["quadrant", "market_growth_pct"], ascending=[True, False]), cut


def place_labels(ax, fig, xs, ys, labels) -> None:
    """Put each label at the first nearby position that doesn't overlap a label already placed."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    placed = []
    frame = ax.get_window_extent(renderer)
    offsets = [(5, 4, "left"), (5, -11, "left"), (-5, 4, "right"), (-5, -11, "right"), (5, 14, "left"), (5, -21, "left")]
    for x, y, text in sorted(zip(xs, ys, labels), key=lambda t: -t[1]):
        for dx, dy, ha in offsets:
            a = ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", fontsize=7.5, ha=ha)
            box = a.get_window_extent(renderer).expanded(1.05, 1.15)
            inside = frame.x0 <= box.x0 and box.x1 <= frame.x1 and frame.y0 <= box.y0 and box.y1 <= frame.y1
            if inside and not any(box.overlaps(b) for b in placed):
                placed.append(box)
                break
            a.remove()
        else:
            placed.append(ax.annotate(text, (x, y), xytext=(5, 4), textcoords="offset points",
                                      fontsize=7.5).get_window_extent(renderer))


def chart_bcg(bcg: pd.DataFrame, cut: float, revenue: pd.DataFrame, year: int) -> None:
    d = bcg.merge(revenue[["molecule", "revenue_cr"]], on="molecule", how="left")
    fig, ax = plt.subplots(figsize=(9, 6))
    for q, g in d.groupby("quadrant"):
        ax.scatter(g.relative_share, g.market_growth_pct, s=g.revenue_cr * 18 + 20,
                   color=QUADRANT_COLOURS[q], alpha=0.75, label=q, edgecolor="white")
    ax.axvline(1.0, color="grey", ls="--", lw=1)
    ax.axhline(cut, color="grey", ls="--", lw=1)
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.xaxis.set_minor_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}" if v in (0.3, 0.5, 2) else ""))
    ax.set_xlabel("Relative market share (own ÷ largest competitor, log scale)")
    ax.set_ylabel(f"Market growth {year} vs {year - 1} (%)")
    ax.set_title(f"Portfolio by BCG quadrant, {year} (bubble = own revenue)")
    ax.legend(loc="upper right", fontsize=8, markerscale=0.5)
    fig.tight_layout()
    place_labels(ax, fig, d.relative_share, d.market_growth_pct, d.molecule)
    fig.savefig(OUT / "bcg_matrix.png", dpi=150)
    plt.close(fig)


def chart_pareto(rank: pd.DataFrame, year: int) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.bar(rank.brand, rank.revenue_cr, color="#264653")
    ax.set_ylabel("Revenue (₹ crore)")
    ax.tick_params(axis="x", rotation=60, labelsize=8)
    ax2 = ax.twinx()
    ax2.plot(rank.brand, rank.cumulative_share_pct, color="#e76f51", marker="o", ms=3)
    ax2.axhline(80, color="#e76f51", ls=":", lw=1)
    ax2.set_ylabel("Cumulative share of revenue (%)")
    ax2.set_ylim(0, 105)
    ax.set_title(f"Brand revenue concentration, {year}")
    fig.tight_layout()
    fig.savefig(OUT / "pareto.png", dpi=150)
    plt.close(fig)


def chart_share_trend(trend: pd.DataFrame, molecule: str, zone: str) -> None:
    p = trend.pivot(index="month_start", columns="company_name", values="share").fillna(0) * 100
    p.index = pd.to_datetime(p.index)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for c in p.columns:
        ax.plot(p.index, p[c], label=c, lw=2.2 if c == "Aurevia Pharma" else 1.2)
    ax.set_ylabel("Share of units (%)")
    ax.set_title(f"{molecule} share by company, {zone} zone")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "share_trend.png", dpi=150)
    plt.close(fig)


def chart_revenue_trend() -> None:
    m = query("SELECT month_start, therapy_area, SUM(revenue_inr)/1e7 AS revenue_cr "
              "FROM vw_sales_monthly GROUP BY month_start, therapy_area")
    p = m.pivot(index="month_start", columns="therapy_area", values="revenue_cr")
    p.index = pd.to_datetime(p.index)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    p.plot(ax=ax)
    ax.set_ylabel("Revenue (₹ crore per month)")
    ax.set_title("Monthly revenue by therapy area")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "revenue_by_therapy.png", dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--molecule", default="Atorvastatin", help="molecule for the competitor trend chart")
    ap.add_argument("--zone", default="West", help="zone for the competitor trend chart")
    args = ap.parse_args()

    cy = args.year or int(query("SELECT MAX(year) AS y FROM dim_date").y[0])
    q = named_queries("analysis_queries.sql")
    OUT.mkdir(parents=True, exist_ok=True)

    kpis = query(q["kpis_by_year"])
    therapy = query(q["therapy_growth"])
    pv = price_volume(query(q["brand_price_volume"], {"cy": cy}))
    rank = query(q["brand_revenue_rank"], {"cy": cy})
    zones = query(q["zone_performance"])
    bcg, cut = classify_bcg(query(q["bcg"]))
    shift = query(q["share_shift"], {"cy": cy})
    trend = query(q["competitor_share_trend"], {"molecule": args.molecule, "zone": args.zone})
    price_pos = query(q["competitor_price_position"], {"cy": cy})
    gaps = query(q["opportunity_gaps"], {"min_growth": 10, "max_share": 12})

    tables = dict(kpis_by_year=kpis, therapy_growth=therapy, brand_price_volume=pv, brand_pareto=rank,
                  zone_performance=zones, bcg=bcg, share_shift=shift, competitor_share_trend=trend,
                  competitor_price_position=price_pos, opportunity_gaps=gaps)
    for name, df in tables.items():
        df.to_csv(OUT / f"{name}.csv", index=False)

    mol_rev = (rank.groupby("molecule", as_index=False).revenue_cr.sum())
    chart_bcg(bcg, cut, mol_rev, cy)
    chart_pareto(rank, cy)
    chart_share_trend(trend, args.molecule, args.zone)
    chart_revenue_trend()

    # ---- headline findings
    k = kpis.set_index("year")
    rev_growth = 100 * (k.revenue_cr[cy] / k.revenue_cr[cy - 1] - 1)
    n80 = int((rank.cumulative_share_pct < 80).sum() + 1)
    worst = shift.iloc[0]
    tr = trend[trend.company_name == "Aurevia Pharma"].set_index("month_start").share * 100
    met = pv.set_index("molecule").loc["Metformin"]
    quad = bcg.groupby("quadrant").molecule.apply(lambda s: ", ".join(s)).to_dict()

    lines = [
        f"# Findings, {cy}",
        "",
        "## What is growing",
        f"- Revenue ₹{k.revenue_cr[cy]:.1f} cr in {cy}, up {rev_growth:.1f}% on {cy - 1}; "
        f"target achievement {k.target_achievement_pct[cy]:.1f}%.",
        f"- Fastest-growing brands: " + ", ".join(f"{r.brand} {r.revenue_growth_pct:+.1f}%" for r in pv.head(3).itertuples()) + ".",
        f"- Metformin: price cut {met.price_change_pct:+.1f}% per pack, units {met.units_growth_pct:+.1f}%, "
        f"revenue {met.revenue_growth_pct:+.1f}% (volume effect ₹{met.volume_effect / 1e5:,.0f} lakh, "
        f"price effect ₹{met.price_effect / 1e5:,.0f} lakh).",
        "",
        "## What has value",
        f"- {n80} of {len(rank)} brands make up 80% of revenue; top brand {rank.brand[0]} "
        f"(₹{rank.revenue_cr[0]:.1f} cr).",
        f"- BCG (growth cut-off = median {cut:.1f}%, relative share > 1 = leader):",
        *[f"  - {qn}: {quad.get(qn, '-')}" for qn in ["Star", "Cash cow", "Question mark", "Dog"]],
        "",
        "## Competition",
        f"- Largest share loss: {worst.molecule}, {worst.zone} zone, {worst.share_py_pct}% → "
        f"{worst.share_cy_pct}% ({worst.change_pp:+.1f} pp).",
        f"- {args.molecule} {args.zone}: Aurevia share {tr.loc[:'2024-06-01'].iloc[-1]:.1f}% in Jun 2024 "
        f"→ {tr.min():.1f}% at the low after Zenquil Generics' launch.",
        "",
        "## What might work next",
        *[f"- {g.molecule}, {g.zone}: market +{g.market_growth_pct}%, own share {g.own_share_pct}%, "
          f"{g.units_held_by_competitors:,} units held by competitors." for g in gaps.itertuples()],
    ]
    (OUT / "findings.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nwrote {len(tables)} tables + 4 charts -> {OUT.relative_to(ROOT)}")



if __name__ == "__main__":
    main()
