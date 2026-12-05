"""
Stage 4 - forecast monthly demand (units) and revenue per therapy area.

Method
    1. Monthly own units per therapy area from fact_sales (36 points each).
    2. Hold out the last 6 months as a test set (never shuffled: time order matters).
    3. Baseline: seasonal naive - each test month = the same month one year earlier.
    4. SARIMA: try a few small (p,d,q)(P,D,Q,12) orders on the training months, keep the lowest AIC.
    5. Score both on the test months with MAPE; the lower MAPE wins for that therapy area.
    6. Refit the winner on all 36 months and forecast the next 6, with an 80% interval for SARIMA.
    7. Revenue forecast = units x the therapy area's average price per pack in the last month.

Writes
    pharma.db tables:  forecast, forecast_accuracy
    reports/forecast/  forecast.csv, forecast_accuracy.csv, forecast.png

Usage
    python src/forecast.py
"""
from __future__ import annotations

import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX

from db import ROOT, connect, query

OUT = ROOT / "reports" / "forecast"
HOLDOUT, HORIZON, SEASON = 6, 6, 12
CANDIDATES = [  # (order, seasonal_order, trend) - small models: only 30 training points
    ((0, 1, 1), (0, 1, 1, SEASON), "n"),
    ((1, 1, 0), (0, 1, 0, SEASON), "n"),
    ((1, 0, 0), (0, 1, 1, SEASON), "c"),
    ((0, 1, 1), (0, 1, 0, SEASON), "n"),
]


def mape(actual: np.ndarray, forecast: np.ndarray) -> float:
    return float(np.mean(np.abs((actual - forecast) / actual)) * 100)


def seasonal_naive(history: pd.Series, steps: int) -> np.ndarray:
    return np.array([history.iloc[len(history) - SEASON + (i % SEASON)] for i in range(steps)], dtype=float)


def fit_spec(y: pd.Series, spec):
    order, sorder, trend = spec
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # keep statsmodels' default stationarity/invertibility constraints: with only 36 points,
        # turning them off lets the model wander and produces unstable forecasts
        return SARIMAX(y, order=order, seasonal_order=sorder, trend=trend).fit(disp=False)


def fit_sarima(y: pd.Series):
    """Return (fitted result, label, spec) for the candidate with the lowest AIC on y."""
    best = None
    for spec in CANDIDATES:
        order, sorder, trend = spec
        res = fit_spec(y, spec)
        if best is None or res.aic < best[0].aic:
            best = (res, f"SARIMA({order[0]},{order[1]},{order[2]})({sorder[0]},{sorder[1]},{sorder[2]})[12]"
                    + (" +const" if trend == "c" else ""), spec)
    return best


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    m = query("SELECT therapy_area, month_start, SUM(units) AS units, SUM(revenue_inr) AS revenue_inr "
              "FROM vw_sales_monthly GROUP BY therapy_area, month_start ORDER BY month_start")
    m["month_start"] = pd.to_datetime(m.month_start)

    accuracy, forecasts = [], []
    for therapy, g in m.groupby("therapy_area"):
        y = g.set_index("month_start").units.astype(float).asfreq("MS")
        train, test = y.iloc[:-HOLDOUT], y.iloc[-HOLDOUT:]

        base_fc = seasonal_naive(train, HOLDOUT)
        sar, label, spec = fit_sarima(train)    # model chosen on training months only
        sar_fc = sar.forecast(HOLDOUT).values
        mape_base, mape_sar = mape(test.values, base_fc), mape(test.values, sar_fc)
        winner = "SARIMA" if mape_sar < mape_base else "Seasonal naive"
        accuracy.append(dict(therapy_area=therapy, sarima_model=label, mape_seasonal_naive=round(mape_base, 2),
                             mape_sarima=round(mape_sar, 2), chosen_model=winner))

        future = pd.date_range(y.index[-1] + pd.offsets.MonthBegin(), periods=HORIZON, freq="MS")
        if winner == "SARIMA":
            full = fit_spec(y, spec)             # same validated model, refit on all months
            pred = full.get_forecast(HORIZON)
            point = pred.predicted_mean.values
            ci = pred.conf_int(alpha=0.2).values               # 80% interval
            lo, hi = ci[:, 0], ci[:, 1]
        else:
            point = seasonal_naive(y, HORIZON)
            lo = hi = np.full(HORIZON, np.nan)

        last = g.iloc[-1]
        price = last.revenue_inr / last.units
        for d, p, l, h in zip(future, point, lo, hi):
            forecasts.append(dict(therapy_area=therapy, month_start=d.strftime("%Y-%m-%d"),
                                  units_forecast=int(round(p)),
                                  units_lo80=None if np.isnan(l) else int(round(l)),
                                  units_hi80=None if np.isnan(h) else int(round(h)),
                                  revenue_forecast_inr=round(p * price, 2), model=winner))

    acc = pd.DataFrame(accuracy)
    fc = pd.DataFrame(forecasts)
    with connect() as con:
        acc.to_sql("forecast_accuracy", con, if_exists="replace", index=False)
        fc.to_sql("forecast", con, if_exists="replace", index=False)
    acc.to_csv(OUT / "forecast_accuracy.csv", index=False)
    fc.to_csv(OUT / "forecast.csv", index=False)

    # chart: actual + forecast per therapy area
    areas = sorted(m.therapy_area.unique())
    fig, axes = plt.subplots(2, 3, figsize=(13, 6.5), sharex=True)
    for ax, t in zip(axes.flat, areas):
        a = m[m.therapy_area == t]
        f = fc[fc.therapy_area == t]
        fx = pd.to_datetime(f.month_start)
        ax.plot(a.month_start, a.units / 1e3, color="#264653", lw=1.5, label="actual")
        ax.plot(fx, f.units_forecast / 1e3, color="#e76f51", lw=1.8, label="forecast")
        if f.units_lo80.notna().all():
            ax.fill_between(fx, f.units_lo80 / 1e3, f.units_hi80 / 1e3, color="#e76f51", alpha=0.2, label="80% interval")
        r = acc.set_index("therapy_area").loc[t]
        ax.set_title(f"{t}  (MAPE {min(r.mape_sarima, r.mape_seasonal_naive):.1f}%, {r.chosen_model})", fontsize=9)
        ax.tick_params(labelsize=7)
    axes.flat[0].set_ylabel("Units ('000 packs)")
    axes.flat[3].set_ylabel("Units ('000 packs)")
    axes.flat[0].legend(fontsize=7)
    fig.suptitle("Monthly units by therapy area: actual and 6-month forecast")
    fig.tight_layout()
    fig.savefig(OUT / "forecast.png", dpi=150)
    plt.close(fig)

    pd.set_option("display.width", 160)
    print(acc.to_string(index=False))
    tot = fc.groupby("month_start")[["units_forecast", "revenue_forecast_inr"]].sum()
    print(f"\nnext {HORIZON} months: {tot.units_forecast.sum():,} units, "
          f"₹{tot.revenue_forecast_inr.sum() / 1e7:.1f} cr forecast revenue")
    print(f"wrote tables forecast, forecast_accuracy -> pharma.db and {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
