-- Reusable views for analysis, Power BI and the monthly report.

-- 1. Own sales, denormalised: one row per SKU x HQ x month with all labels.
CREATE VIEW vw_sales_monthly AS
SELECT d.month_start, d.year, d.month, d.fiscal_year,
       p.sku_code, p.brand, p.strength, p.molecule, p.therapy_area,
       r.zone, r.state, r.hq,
       f.units, f.revenue_inr, f.target_units
FROM fact_sales f
JOIN dim_date    d ON d.date_key    = f.date_key
JOIN dim_product p ON p.product_key = f.product_key
JOIN dim_region  r ON r.region_key  = f.region_key;

-- 2. Market share by molecule x zone x month (units based).
CREATE VIEW vw_market_share AS
SELECT d.month_start, p.molecule, p.therapy_area, r.zone,
       SUM(CASE WHEN c.is_own_company = 1 THEN m.units ELSE 0 END)          AS own_units,
       SUM(m.units)                                                         AS market_units,
       1.0 * SUM(CASE WHEN c.is_own_company = 1 THEN m.units ELSE 0 END)
           / NULLIF(SUM(m.units), 0)                                        AS own_share
FROM fact_market m
JOIN dim_product p ON p.product_key = m.product_key
JOIN dim_company c ON c.company_key = p.company_key
JOIN dim_region  r ON r.region_key  = m.region_key
JOIN dim_date    d ON d.date_key    = m.date_key
GROUP BY d.month_start, p.molecule, p.therapy_area, r.zone;

-- 3. Brand revenue by calendar year with YoY growth (window function LAG).
CREATE VIEW vw_brand_yoy AS
WITH yearly AS (
    SELECT p.brand, p.molecule, p.therapy_area, d.year,
           SUM(f.revenue_inr) AS revenue_inr, SUM(f.units) AS units
    FROM fact_sales f
    JOIN dim_product p ON p.product_key = f.product_key
    JOIN dim_date    d ON d.date_key    = f.date_key
    GROUP BY p.brand, p.molecule, p.therapy_area, d.year
)
SELECT brand, molecule, therapy_area, year, revenue_inr, units,
       LAG(revenue_inr) OVER (PARTITION BY brand ORDER BY year) AS prev_revenue_inr,
       ROUND(100.0 * (revenue_inr - LAG(revenue_inr) OVER (PARTITION BY brand ORDER BY year))
             / LAG(revenue_inr) OVER (PARTITION BY brand ORDER BY year), 1) AS yoy_pct
FROM yearly;

-- 4. BCG inputs per molecule for the latest full year vs the year before.
--    market_growth_pct: molecule market units growth (all companies)
--    relative_share   : own share / largest competitor share (> 1 = leader)
CREATE VIEW vw_molecule_bcg AS
WITH company_units AS (
    SELECT p.molecule, p.therapy_area, c.company_name, c.is_own_company, d.year,
           SUM(m.units) AS units
    FROM fact_market m
    JOIN dim_product p ON p.product_key = m.product_key
    JOIN dim_company c ON c.company_key = p.company_key
    JOIN dim_date    d ON d.date_key    = m.date_key
    GROUP BY p.molecule, p.therapy_area, c.company_name, c.is_own_company, d.year
),
shares AS (
    SELECT *, 1.0 * units / SUM(units) OVER (PARTITION BY molecule, year) AS share
    FROM company_units
),
latest AS (SELECT MAX(year) AS y FROM dim_date),
per_molecule AS (
    SELECT s.molecule, s.therapy_area,
           SUM(CASE WHEN s.year = l.y     THEN s.units END) AS market_units_cy,
           SUM(CASE WHEN s.year = l.y - 1 THEN s.units END) AS market_units_py,
           MAX(CASE WHEN s.year = l.y AND s.is_own_company = 1 THEN s.share END) AS own_share,
           MAX(CASE WHEN s.year = l.y AND s.is_own_company = 0 THEN s.share END) AS top_competitor_share
    FROM shares s CROSS JOIN latest l
    GROUP BY s.molecule, s.therapy_area
)
SELECT molecule, therapy_area, market_units_cy, market_units_py,
       ROUND(100.0 * (market_units_cy - market_units_py) / market_units_py, 1) AS market_growth_pct,
       ROUND(100.0 * own_share, 1)                                            AS own_share_pct,
       ROUND(own_share / top_competitor_share, 2)                             AS relative_share
FROM per_molecule;

-- 5. Opportunity gaps: fast-growing molecule markets where own share is low, by zone.
CREATE VIEW vw_opportunity_gaps AS
WITH zone_year AS (
    SELECT p.molecule, r.zone, d.year,
           SUM(m.units) AS market_units,
           SUM(CASE WHEN c.is_own_company = 1 THEN m.units ELSE 0 END) AS own_units
    FROM fact_market m
    JOIN dim_product p ON p.product_key = m.product_key
    JOIN dim_company c ON c.company_key = p.company_key
    JOIN dim_region  r ON r.region_key  = m.region_key
    JOIN dim_date    d ON d.date_key    = m.date_key
    GROUP BY p.molecule, r.zone, d.year
),
latest AS (SELECT MAX(year) AS y FROM dim_date)
SELECT cy.molecule, cy.zone,
       cy.market_units                                                      AS market_units_cy,
       ROUND(100.0 * (cy.market_units - py.market_units) / py.market_units, 1) AS market_growth_pct,
       ROUND(100.0 * cy.own_units / cy.market_units, 1)                    AS own_share_pct,
       cy.market_units - cy.own_units                                       AS units_held_by_competitors
FROM zone_year cy
JOIN zone_year py ON py.molecule = cy.molecule AND py.zone = cy.zone AND py.year = cy.year - 1
CROSS JOIN latest l
WHERE cy.year = l.y;
