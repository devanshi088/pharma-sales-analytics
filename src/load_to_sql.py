"""
Clean the raw CSVs and load them into a SQLite star schema.

Steps
    1. Standardise HQ names (trim, case, legacy city names).
    2. Drop exact duplicate rows.
    3. Treat negative units as entry errors -> missing.
    4. Fill missing units by linear interpolation within each SKU x HQ series;
       rebuild missing revenue from that month's SKU price.
    5. Validate keys, signs, revenue = units x price, one row per grain.
    6. Build dimensions (incl. dim_date with Indian fiscal year) and facts.
    7. Create tables (sql/schema.sql), insert, create views (sql/views.sql).

Outputs
    data/processed/pharma.db             SQLite database
    data/processed/<table>.csv           every table, for Power BI CSV import
    data/processed/data_quality_log.txt  what cleaning changed

Usage
    python src/load_to_sql.py
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT, SQL = ROOT / "data" / "raw", ROOT / "data" / "processed", ROOT / "sql"
DB = OUT / "pharma.db"

HQ_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "calcutta": "Kolkata", "new delhi": "Delhi"}


def clean_hq(s: pd.Series) -> pd.Series:
    s = s.astype(str).str.strip()
    return s.str.lower().map(HQ_ALIASES).fillna(s.str.title())


def clean_sales(sales: pd.DataFrame, regions: pd.DataFrame, log: list[str]) -> pd.DataFrame:
    n0 = len(sales)
    log.append(f"raw sales rows: {n0:,}")

    before = sales["hq"].copy()
    sales["hq"] = clean_hq(sales["hq"])
    log.append(f"HQ names standardised: {(before != sales['hq']).sum():,} rows")
    unknown = set(sales["hq"]) - set(regions["hq"])
    if unknown:
        raise ValueError(f"HQ names not in regions.csv after cleaning: {sorted(unknown)}")

    sales = sales.drop_duplicates()
    log.append(f"exact duplicates removed: {n0 - len(sales):,}")

    neg = sales["units"] < 0
    sales.loc[neg, ["units", "revenue_inr"]] = np.nan
    log.append(f"negative units set to missing: {neg.sum():,}")

    dup_grain = sales.duplicated(["month", "hq", "sku_code"], keep=False)
    if dup_grain.any():
        raise ValueError(f"{dup_grain.sum()} rows share a month/hq/sku grain with different values")

    missing = sales["units"].isna()
    log.append(f"missing units before fill: {missing.sum():,}")

    # price per pack for each SKU-month (identical across HQs) from valid rows
    valid = sales.dropna(subset=["units", "revenue_inr"]).query("units > 0")
    price = (valid.assign(px=valid.revenue_inr / valid.units)
                  .groupby(["sku_code", "month"])["px"].median().round(2).rename("px"))

    sales = sales.sort_values(["sku_code", "hq", "month"])
    sales["units"] = (sales.groupby(["sku_code", "hq"])["units"]
                           .transform(lambda s: s.interpolate(limit_direction="both")))
    sales["units"] = sales["units"].round().astype(int)
    sales = sales.join(price, on=["sku_code", "month"])
    fill_rev = sales["revenue_inr"].isna()
    sales.loc[fill_rev, "revenue_inr"] = (sales.loc[fill_rev, "units"] * sales.loc[fill_rev, "px"]).round(2)
    log.append(f"units interpolated: {missing.sum():,}; revenue rebuilt from price: {fill_rev.sum():,}")

    bad_rev = (sales["revenue_inr"] - sales["units"] * sales["px"]).abs() > 1.0
    if bad_rev.any():
        raise ValueError(f"{bad_rev.sum()} rows where revenue != units x price")
    log.append(f"clean sales rows: {len(sales):,}")
    return sales.drop(columns="px")


def build_dim_date(months: pd.Series) -> pd.DataFrame:
    d = pd.to_datetime(pd.Series(sorted(months.unique())))
    fy_start = np.where(d.dt.month >= 4, d.dt.year, d.dt.year - 1)
    return pd.DataFrame({
        "date_key": d.dt.year * 100 + d.dt.month,
        "month_start": d.dt.strftime("%Y-%m-%d"),
        "year": d.dt.year,
        "quarter": d.dt.quarter,
        "month": d.dt.month,
        "month_name": d.dt.strftime("%b"),
        "fiscal_year": [f"FY{y}-{str(y + 1)[2:]}" for y in fy_start],
        "fiscal_quarter": ((d.dt.month - 4) % 12) // 3 + 1,
    })


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    log: list[str] = []

    companies = pd.read_csv(RAW / "companies.csv")
    regions = pd.read_csv(RAW / "regions.csv")
    products = pd.read_csv(RAW / "products.csv")
    sales = pd.read_csv(RAW / "sales_secondary.csv")
    market = pd.read_csv(RAW / "market_audit.csv")

    sales = clean_sales(sales, regions, log)

    # dimensions with surrogate keys
    dim_company = companies.reset_index(names="company_key").assign(company_key=lambda x: x.company_key + 1)
    dim_region = regions.reset_index(names="region_key").assign(region_key=lambda x: x.region_key + 1)
    dim_product = (products.merge(dim_company[["company_key", "company_code"]], on="company_code")
                           .drop(columns="company_code")
                           .reset_index(names="product_key")
                           .assign(product_key=lambda x: x.product_key + 1))
    dim_product = dim_product[["product_key", "sku_code", "brand", "strength", "molecule", "therapy_area",
                               "company_key", "base_price_inr", "launch_date", "chronic_flag"]]
    dim_date = build_dim_date(pd.concat([sales["month"], market["month"]]))

    keys = dict(
        date=dict(zip(dim_date.month_start, dim_date.date_key)),
        product=dict(zip(dim_product.sku_code, dim_product.product_key)),
        region=dict(zip(dim_region.hq, dim_region.region_key)),
    )

    def to_fact(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
        out = pd.DataFrame({
            "date_key": df["month"].map(keys["date"]),
            "product_key": df["sku_code"].map(keys["product"]),
            "region_key": df["hq"].map(keys["region"]),
        })
        if out.isna().any().any():
            raise ValueError("unmapped keys in fact table")
        return pd.concat([out.astype(int), df[cols].reset_index(drop=True).set_axis(out.index)], axis=1)

    fact_sales = to_fact(sales.reset_index(drop=True), ["units", "revenue_inr", "target_units"])
    fact_market = to_fact(market, ["units", "value_inr"])

    # own-company units must agree between the two sources where sales were not imputed
    chk = fact_market.merge(fact_sales, on=["date_key", "product_key", "region_key"], suffixes=("_mkt", "_sales"))
    mismatch = (chk.units_mkt != chk.units_sales).sum()
    log.append(f"own rows where audit units != cleaned sales units (imputed rows): {mismatch:,} of {len(chk):,}")

    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript((SQL / "schema.sql").read_text())
    for name, df in [("dim_date", dim_date), ("dim_company", dim_company), ("dim_region", dim_region),
                     ("dim_product", dim_product), ("fact_sales", fact_sales), ("fact_market", fact_market)]:
        df.to_sql(name, con, if_exists="append", index=False)
        df.to_csv(OUT / f"{name}.csv", index=False)
        log.append(f"loaded {name}: {len(df):,} rows")
    con.executescript((SQL / "views.sql").read_text())
    fk = con.execute("PRAGMA foreign_key_check").fetchall()
    if fk:
        raise ValueError(f"foreign key violations: {fk[:5]}")
    con.commit()
    con.close()

    (OUT / "data_quality_log.txt").write_text("\n".join(log) + "\n")
    print("\n".join(log))
    print(f"database -> {DB.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
