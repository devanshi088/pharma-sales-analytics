"""
Generate a synthetic Indian pharma dataset: company secondary sales + market audit.

All company and brand names are fictional. Molecule names are real generic names.
The data is seeded, so every run produces identical files.

Outputs (data/raw/):
    companies.csv        one row per company
    regions.csv          zone -> state -> HQ
    products.csv         one row per SKU (own + competitor)
    sales_secondary.csv  own-company sales export (deliberately dirty)
    market_audit.csv     all companies' units/value by SKU x HQ x month (clean)

Model for market units of molecule m in HQ r, month t:
    market = base_m * size_r * (1 + growth_m)^(t/12) * season_therapy(month)
             * market_shock(m, t) * hq_shock(r, t) * event_expansion
Brand units = market * share, where share = normalised brand weights
(base weight * zone multiplier * drift * events).

Usage:
    python src/generate_data.py            # writes to data/raw
    python src/generate_data.py --seed 7   # different but reproducible data
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

START, END = "2023-01-01", "2025-12-01"

# ---------------------------------------------------------------- companies
COMPANIES = pd.DataFrame(
    [
        ("AV", "Aurevia Pharma", 1),
        ("KL", "Kestrel Lifesciences", 0),
        ("OR", "Orvane Pharma", 0),
        ("TL", "Talmira Labs", 0),
        ("ZG", "Zenquil Generics", 0),
    ],
    columns=["company_code", "company_name", "is_own_company"],
)

# ---------------------------------------------------------------- geography
# (zone, state, hq, size factor relative to an average HQ)
REGIONS = pd.DataFrame(
    [
        ("North", "Delhi", "Delhi", 2.0),
        ("North", "Uttar Pradesh", "Lucknow", 1.1),
        ("North", "Uttar Pradesh", "Kanpur", 0.8),
        ("North", "Rajasthan", "Jaipur", 1.0),
        ("North", "Punjab", "Ludhiana", 0.8),
        ("West", "Maharashtra", "Mumbai", 2.0),
        ("West", "Maharashtra", "Pune", 1.3),
        ("West", "Maharashtra", "Nagpur", 0.8),
        ("West", "Gujarat", "Ahmedabad", 1.4),
        ("West", "Madhya Pradesh", "Indore", 0.9),
        ("South", "Karnataka", "Bengaluru", 1.7),
        ("South", "Tamil Nadu", "Chennai", 1.6),
        ("South", "Tamil Nadu", "Coimbatore", 0.8),
        ("South", "Telangana", "Hyderabad", 1.6),
        ("South", "Kerala", "Kochi", 0.9),
        ("East", "West Bengal", "Kolkata", 1.6),
        ("East", "Odisha", "Bhubaneswar", 0.8),
        ("East", "Bihar", "Patna", 1.0),
        ("East", "Assam", "Guwahati", 0.7),
        ("East", "Jharkhand", "Ranchi", 0.7),
    ],
    columns=["zone", "state", "hq", "size"],
)

# ---------------------------------------------------------------- seasonality
# Monthly multipliers Jan..Dec, normalised to mean 1 below.
SEASON = {
    "Cardiac":        [1.00, 0.98, 1.02, 0.99, 1.00, 0.99, 1.01, 1.01, 1.00, 1.02, 0.98, 1.00],
    "Anti-diabetic":  [1.00, 0.98, 1.02, 0.99, 1.00, 0.99, 1.01, 1.01, 1.00, 1.01, 0.99, 1.00],
    "Anti-infective": [1.10, 1.00, 0.92, 0.85, 0.85, 0.95, 1.25, 1.30, 1.20, 1.05, 1.00, 1.10],
    "Respiratory":    [1.25, 1.15, 1.10, 0.90, 0.85, 0.88, 1.00, 1.05, 1.00, 1.00, 1.15, 1.25],
    "Gastro":         [0.95, 0.95, 1.00, 1.05, 1.12, 1.10, 1.10, 1.05, 1.00, 0.95, 0.92, 0.95],
    "Pain":           [1.08, 1.02, 0.98, 0.95, 0.95, 1.00, 1.05, 1.05, 1.00, 0.98, 1.00, 1.05],
}
SEASON = {k: np.array(v) / np.mean(v) for k, v in SEASON.items()}

# ---------------------------------------------------------------- molecules
# growth  = annual market volume growth
# base    = market packs per month in an average HQ (size 1.0)
# own     = Aurevia base weight; comp = competitor base weights
# own_skus= (strength, split of own units, price per pack in INR)
# comp_px = competitor price as a share of Aurevia's first SKU price
COMP_PX = {"KL": 0.95, "OR": 0.90, "TL": 0.85}
MOLECULES = {
    # Cardiac
    "Atorvastatin":  dict(code="ATR", therapy="Cardiac", chronic=1, growth=0.01, base=12000, own=0.34,
                          comp={"KL": 0.26, "OR": 0.22, "TL": 0.18},
                          own_skus=[("10 mg", 0.45, 98.0), ("20 mg", 0.35, 165.0), ("40 mg", 0.20, 255.0)]),
    "Rosuvastatin":  dict(code="RSV", therapy="Cardiac", chronic=1, growth=0.12, base=9000, own=0.36,
                          comp={"KL": 0.28, "OR": 0.20, "TL": 0.16},
                          own_skus=[("10 mg", 0.60, 185.0), ("20 mg", 0.40, 290.0)]),
    "Telmisartan":   dict(code="TLM", therapy="Cardiac", chronic=1, growth=0.11, base=11000, own=0.37,
                          comp={"KL": 0.30, "OR": 0.15, "TL": 0.22},
                          own_skus=[("40 mg", 0.65, 120.0), ("80 mg", 0.35, 195.0)]),
    "Amlodipine":    dict(code="AML", therapy="Cardiac", chronic=1, growth=0.04, base=10000, own=0.18,
                          comp={"KL": 0.35, "OR": 0.27, "TL": 0.20},
                          own_skus=[("5 mg", 1.00, 42.0)]),
    # Anti-diabetic
    "Metformin":     dict(code="MET", therapy="Anti-diabetic", chronic=1, growth=0.07, base=16000, own=0.24,
                          comp={"KL": 0.30, "OR": 0.26, "TL": 0.20},
                          own_skus=[("500 mg SR", 0.55, 38.0), ("1000 mg SR", 0.45, 62.0)]),
    "Glimepiride":   dict(code="GLM", therapy="Anti-diabetic", chronic=1, growth=0.02, base=7000, own=0.15,
                          comp={"KL": 0.40, "OR": 0.25, "TL": 0.20},
                          own_skus=[("1 mg", 0.55, 55.0), ("2 mg", 0.45, 88.0)]),
    "Sitagliptin":   dict(code="STG", therapy="Anti-diabetic", chronic=1, growth=0.16, base=6000, own=0.14,
                          comp={"KL": 0.38, "OR": 0.28, "TL": 0.20},
                          own_skus=[("50 mg", 0.50, 145.0), ("100 mg", 0.50, 230.0)]),
    "Dapagliflozin": dict(code="DPG", therapy="Anti-diabetic", chronic=1, growth=0.32, base=3500, own=0.12,
                          comp={"KL": 0.40, "OR": 0.30, "TL": 0.18},
                          own_skus=[("10 mg", 1.00, 210.0)]),
    # Anti-infective
    "Amoxicillin + Clavulanate": dict(code="AMC", therapy="Anti-infective", chronic=0, growth=0.035, base=9000,
                          own=0.40, comp={"KL": 0.25, "OR": 0.20, "TL": 0.15},
                          own_skus=[("625 mg", 1.00, 205.0)]),
    "Azithromycin":  dict(code="AZI", therapy="Anti-infective", chronic=0, growth=0.03, base=7000, own=0.22,
                          comp={"KL": 0.33, "OR": 0.27, "TL": 0.18},
                          own_skus=[("500 mg", 1.00, 118.0)]),
    "Cefixime":      dict(code="CFX", therapy="Anti-infective", chronic=0, growth=0.01, base=6000, own=0.16,
                          comp={"KL": 0.36, "OR": 0.28, "TL": 0.20},
                          own_skus=[("200 mg", 1.00, 109.0)]),
    # Gastro
    "Pantoprazole":  dict(code="PAN", therapy="Gastro", chronic=0, growth=0.03, base=14000, own=0.42,
                          comp={"KL": 0.25, "OR": 0.18, "TL": 0.15},
                          own_skus=[("40 mg", 1.00, 135.0)]),
    "Rabeprazole":   dict(code="RAB", therapy="Gastro", chronic=0, growth=0.08, base=7000, own=0.20,
                          comp={"KL": 0.38, "OR": 0.24, "TL": 0.18},
                          own_skus=[("20 mg", 1.00, 128.0)]),
    "Ondansetron":   dict(code="OND", therapy="Gastro", chronic=0, growth=0.05, base=5000, own=0.30,
                          comp={"KL": 0.28, "OR": 0.18, "TL": 0.24},
                          own_skus=[("4 mg", 1.00, 52.0)]),
    # Respiratory
    "Montelukast":   dict(code="MNT", therapy="Respiratory", chronic=0, growth=0.13, base=6000, own=0.37,
                          comp={"KL": 0.27, "OR": 0.20, "TL": 0.16},
                          own_skus=[("10 mg", 1.00, 175.0)]),
    "Levocetirizine": dict(code="LVC", therapy="Respiratory", chronic=0, growth=0.10, base=5000, own=0.15,
                          comp={"KL": 0.35, "OR": 0.30, "TL": 0.20},
                          own_skus=[("5 mg", 1.00, 48.0)]),
    # Pain
    "Paracetamol":   dict(code="PCM", therapy="Pain", chronic=0, growth=0.03, base=20000, own=0.38,
                          comp={"KL": 0.26, "OR": 0.20, "TL": 0.16},
                          own_skus=[("650 mg", 1.00, 30.0)]),
    "Aceclofenac + Paracetamol": dict(code="ACP", therapy="Pain", chronic=0, growth=0.06, base=8000, own=0.26,
                          comp={"KL": 0.30, "OR": 0.24, "TL": 0.20},
                          own_skus=[("100/325 mg", 1.00, 68.0)]),
    "Diclofenac":    dict(code="DCL", therapy="Pain", chronic=0, growth=-0.03, base=6000, own=0.18,
                          comp={"KL": 0.36, "OR": 0.26, "TL": 0.20},
                          own_skus=[("50 mg", 1.00, 26.0)]),
}

# Slow share drift for some own brands (annual multiplier on weight)
OWN_DRIFT = {"Sitagliptin": 1.15, "Amlodipine": 0.94, "Montelukast": 1.05, "Rabeprazole": 1.04}

# ---------------------------------------------------------------- events
GENERIC_LAUNCH = dict(molecule="Atorvastatin", zone="West", launch="2024-07-01",
                      ramp_months=9, peak_weight=0.30, price_ratio=0.70, market_lift=0.05)
PRICE_CUT = dict(molecule="Metformin", start="2025-01-01", cut=0.10, weight_mult=1.30, ramp_months=3)
WEAK_SPOT = dict(molecule="Dapagliflozin", zone="South", own_mult=0.30)   # opportunity gap
OWN_APRIL_HIKE, COMP_APRIL_HIKE = 0.05, 0.04                              # annual price revisions


def build_products() -> pd.DataFrame:
    rows = []
    for mol, m in MOLECULES.items():
        base_price = m["own_skus"][0][2]
        for strength, _split, price in m["own_skus"]:
            rows.append(dict(sku_code=f"AV-{m['code']}-{strength.split()[0].replace('/', '-')}",
                             brand=f"{mol.split()[0][:5].title()}-AV", strength=strength, molecule=mol,
                             therapy_area=m["therapy"], company_code="AV", base_price=price,
                             launch_date="2015-01-01", chronic_flag=m["chronic"]))
        for comp in m["comp"]:
            strength = m["own_skus"][0][0]
            rows.append(dict(sku_code=f"{comp}-{m['code']}-{strength.split()[0].replace('/', '-')}",
                             brand=f"{mol.split()[0][:5].title()}-{comp}", strength=strength, molecule=mol,
                             therapy_area=m["therapy"], company_code=comp,
                             base_price=round(base_price * COMP_PX[comp], 2),
                             launch_date="2015-01-01", chronic_flag=m["chronic"]))
    g = GENERIC_LAUNCH
    m = MOLECULES[g["molecule"]]
    strength = m["own_skus"][0][0]
    rows.append(dict(sku_code=f"ZG-{m['code']}-{strength.split()[0]}", brand=f"{g['molecule'][:5]}-ZG",
                     strength=strength, molecule=g["molecule"], therapy_area=m["therapy"], company_code="ZG",
                     base_price=round(m["own_skus"][0][2] * g["price_ratio"], 2),
                     launch_date=g["launch"], chronic_flag=m["chronic"]))
    return pd.DataFrame(rows)


def price_path(months: pd.DatetimeIndex, base: float, company: str, molecule: str) -> np.ndarray:
    """Price per pack for each month: April revisions, generic flat, Metformin cut."""
    if company == "ZG":
        return np.full(len(months), base)
    hike = OWN_APRIL_HIKE if company == "AV" else COMP_APRIL_HIKE
    n_hikes = np.array([(d.year - 2023) - (1 if d.month < 4 else 0) for d in months]).clip(min=0)
    px = base * (1 + hike) ** n_hikes
    if company == "AV" and molecule == PRICE_CUT["molecule"]:
        px = np.where(months >= pd.Timestamp(PRICE_CUT["start"]), px * (1 - PRICE_CUT["cut"]), px)
    return np.round(px, 2)


def ramp(months: pd.DatetimeIndex, start: str, n: int) -> np.ndarray:
    """0 before start, linear 1/n .. 1 over n months, then 1."""
    k = np.array([(d.year - pd.Timestamp(start).year) * 12 + d.month - pd.Timestamp(start).month
                  for d in months])
    return np.clip((k + 1) / n, 0, 1) * (k >= 0)


def generate(seed: int) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    months = pd.date_range(START, END, freq="MS")
    T, R = len(months), len(REGIONS)
    t = np.arange(T)
    month_idx = months.month.values - 1
    size = REGIONS["size"].values[:, None]                      # R x 1
    zones = REGIONS["zone"].values
    products = build_products()

    hq_shock = np.exp(rng.normal(0, 0.02, (R, T)))              # shared by all molecules in an HQ-month
    company_name = dict(zip(COMPANIES.company_code, COMPANIES.company_name))
    market_rows, sales_rows = [], []

    for mol, m in MOLECULES.items():
        mkt_shock = np.exp(rng.normal(0, 0.03, T))
        trend = (1 + m["growth"]) ** (t / 12)
        season = SEASON[m["therapy"]][month_idx]
        expected_market = m["base"] * size * trend * season      # R x T, no noise (used for targets)
        market = expected_market * mkt_shock * hq_shock

        # brand weights (R x T each)
        brands = {"AV": np.full((R, T), m["own"])}
        for comp, w in m["comp"].items():
            brands[comp] = np.full((R, T), w)
        for code in brands:                                     # zone-level preference per brand
            zmult = {z: np.exp(rng.normal(0, 0.15)) for z in REGIONS["zone"].unique()}
            brands[code] = brands[code] * np.array([zmult[z] for z in zones])[:, None]
        if mol == WEAK_SPOT["molecule"]:
            brands["AV"] = brands["AV"] * np.where(zones == WEAK_SPOT["zone"], WEAK_SPOT["own_mult"], 1.0)[:, None]
        # sales plan = share at the start of the period, before drift and events
        own_plan_share = (brands["AV"][:, 0] / sum(b[:, 0] for b in brands.values()))[:, None]
        if mol in OWN_DRIFT:
            brands["AV"] = brands["AV"] * OWN_DRIFT[mol] ** (t / 12)
        if mol == PRICE_CUT["molecule"]:
            r = ramp(months, PRICE_CUT["start"], PRICE_CUT["ramp_months"])
            brands["AV"] = brands["AV"] * (1 + (PRICE_CUT["weight_mult"] - 1) * r)
        if mol == GENERIC_LAUNCH["molecule"]:
            g = GENERIC_LAUNCH
            r = ramp(months, g["launch"], g["ramp_months"])
            in_zone = (zones == g["zone"])[:, None]
            brands["ZG"] = g["peak_weight"] * r * in_zone * np.ones((R, T))
            market = market * (1 + g["market_lift"] * r * in_zone)

        total_w = sum(brands.values())

        for code, w in brands.items():
            brand_units = market * w / total_w
            if code == "AV":
                skus = m["own_skus"]
            else:
                skus = [(m["own_skus"][0][0], 1.0, None)]
            for strength, split, _ in skus:
                sku = f"{code}-{m['code']}-{strength.split()[0].replace('/', '-')}"
                prod = products.loc[products.sku_code == sku].iloc[0]
                split_noise = np.exp(rng.normal(0, 0.04, (R, T))) if len(skus) > 1 else 1.0
                units = brand_units * split * split_noise * np.exp(rng.normal(0, 0.05, (R, T)))
                units = np.round(units).astype(int)
                px = price_path(months, prod.base_price, code, mol)
                for ri in range(R):
                    for ti in range(T):
                        if code == "ZG" and w[ri, ti] == 0:
                            continue
                        market_rows.append((months[ti], REGIONS.hq[ri], sku,
                                            company_name[code],
                                            units[ri, ti], round(units[ri, ti] * px[ti], 2)))
                if code == "AV":
                    target = np.round(expected_market * own_plan_share * split * 1.05).astype(int)
                    for ri in range(R):
                        for ti in range(T):
                            sales_rows.append([months[ti], REGIONS.hq[ri], sku, prod.brand,
                                               units[ri, ti], round(units[ri, ti] * px[ti], 2),
                                               target[ri, ti]])

    market_df = pd.DataFrame(market_rows, columns=["month", "hq", "sku_code", "company", "units", "value_inr"])
    sales_df = pd.DataFrame(sales_rows, columns=["month", "hq", "sku_code", "brand", "units",
                                                 "revenue_inr", "target_units"])
    for df in (market_df, sales_df):
        df["month"] = df["month"].dt.strftime("%Y-%m-%d")

    sales_df = make_dirty(sales_df, rng)
    products = products.rename(columns={"base_price": "base_price_inr"})
    return dict(companies=COMPANIES, regions=REGIONS.drop(columns="size"), products=products,
                sales_secondary=sales_df, market_audit=market_df)


def make_dirty(df: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Inject realistic export problems for the cleaning step to fix."""
    df = df.copy()
    df["units"] = df["units"].astype("float")
    df["revenue_inr"] = df["revenue_inr"].astype("float")
    n = len(df)

    miss = rng.choice(n, size=int(n * 0.008), replace=False)            # ~0.8% missing values
    df.loc[miss, ["units", "revenue_inr"]] = np.nan

    neg = rng.choice(np.setdiff1d(np.arange(n), miss), size=12, replace=False)  # sign-flip entry errors
    df.loc[neg, "units"] = -df.loc[neg, "units"]
    df.loc[neg, "revenue_inr"] = -df.loc[neg, "revenue_inr"]

    variants = {"Bengaluru": ["Bangalore", "BENGALURU"], "Mumbai": ["Bombay", "Mumbai "],
                "Pune": ["PUNE", " pune"], "Kolkata": ["Calcutta"], "Delhi": ["New Delhi", "delhi"]}
    for hq, alts in variants.items():
        idx = df.index[df.hq == hq]
        pick = rng.choice(idx, size=int(len(idx) * 0.04), replace=False)
        df.loc[pick, "hq"] = rng.choice(alts, size=len(pick))

    dup = df.sample(frac=0.005, random_state=int(rng.integers(1e9)))     # ~0.5% duplicate rows
    df = pd.concat([df, dup]).sample(frac=1.0, random_state=int(rng.integers(1e9))).reset_index(drop=True)
    return df


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=RAW)
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    tables = generate(args.seed)
    for name, df in tables.items():
        path = args.out / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"{name:16s} {len(df):>7,d} rows -> {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")


if __name__ == "__main__":
    main()
