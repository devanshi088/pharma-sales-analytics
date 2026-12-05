-- Star schema for pharma sales and market performance (SQLite).
-- Facts hold keys + numbers; dimensions hold descriptions once.

PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS vw_sales_monthly;
DROP VIEW  IF EXISTS vw_market_share;
DROP VIEW  IF EXISTS vw_brand_yoy;
DROP VIEW  IF EXISTS vw_molecule_bcg;
DROP VIEW  IF EXISTS vw_opportunity_gaps;
DROP TABLE IF EXISTS fact_sales;
DROP TABLE IF EXISTS fact_market;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_company;
DROP TABLE IF EXISTS dim_region;
DROP TABLE IF EXISTS dim_date;

CREATE TABLE dim_date (
    date_key        INTEGER PRIMARY KEY,          -- YYYYMM, e.g. 202407
    month_start     TEXT    NOT NULL UNIQUE,      -- ISO date, first of month
    year            INTEGER NOT NULL,
    quarter         INTEGER NOT NULL,
    month           INTEGER NOT NULL,
    month_name      TEXT    NOT NULL,
    fiscal_year     TEXT    NOT NULL,             -- Indian FY Apr-Mar, e.g. FY2024-25
    fiscal_quarter  INTEGER NOT NULL              -- Q1 = Apr-Jun
);

CREATE TABLE dim_company (
    company_key     INTEGER PRIMARY KEY,
    company_code    TEXT    NOT NULL UNIQUE,
    company_name    TEXT    NOT NULL,
    is_own_company  INTEGER NOT NULL CHECK (is_own_company IN (0, 1))
);

CREATE TABLE dim_region (
    region_key      INTEGER PRIMARY KEY,
    zone            TEXT    NOT NULL,
    state           TEXT    NOT NULL,
    hq              TEXT    NOT NULL UNIQUE
);

CREATE TABLE dim_product (
    product_key     INTEGER PRIMARY KEY,
    sku_code        TEXT    NOT NULL UNIQUE,
    brand           TEXT    NOT NULL,
    strength        TEXT    NOT NULL,
    molecule        TEXT    NOT NULL,
    therapy_area    TEXT    NOT NULL,
    company_key     INTEGER NOT NULL REFERENCES dim_company(company_key),
    base_price_inr  REAL    NOT NULL,             -- price per pack at Jan 2023 (or launch)
    launch_date     TEXT    NOT NULL,
    chronic_flag    INTEGER NOT NULL CHECK (chronic_flag IN (0, 1))
);

-- Own-company secondary sales (stockist -> chemist), with monthly targets.
CREATE TABLE fact_sales (
    date_key        INTEGER NOT NULL REFERENCES dim_date(date_key),
    product_key     INTEGER NOT NULL REFERENCES dim_product(product_key),
    region_key      INTEGER NOT NULL REFERENCES dim_region(region_key),
    units           INTEGER NOT NULL CHECK (units >= 0),
    revenue_inr     REAL    NOT NULL CHECK (revenue_inr >= 0),
    target_units    INTEGER NOT NULL,
    PRIMARY KEY (date_key, product_key, region_key)
);

-- Market audit: every company's units and value (own company included).
CREATE TABLE fact_market (
    date_key        INTEGER NOT NULL REFERENCES dim_date(date_key),
    product_key     INTEGER NOT NULL REFERENCES dim_product(product_key),
    region_key      INTEGER NOT NULL REFERENCES dim_region(region_key),
    units           INTEGER NOT NULL CHECK (units >= 0),
    value_inr       REAL    NOT NULL CHECK (value_inr >= 0),
    PRIMARY KEY (date_key, product_key, region_key)
);

CREATE INDEX ix_sales_product   ON fact_sales(product_key);
CREATE INDEX ix_sales_region    ON fact_sales(region_key);
CREATE INDEX ix_market_product  ON fact_market(product_key);
CREATE INDEX ix_market_region   ON fact_market(region_key);
