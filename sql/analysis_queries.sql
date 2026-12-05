-- Named analysis queries used by src/analysis.py.
-- Each block starts with "-- name: <name>". Parameters use :name placeholders.

-- name: kpis_by_year
-- Q: Is the business growing? Revenue, units and target achievement per year.
SELECT year,
       ROUND(SUM(revenue_inr) / 1e7, 1)                 AS revenue_cr,
       SUM(units)                                       AS units,
       ROUND(100.0 * SUM(units) / SUM(target_units), 1) AS target_achievement_pct
FROM vw_sales_monthly
GROUP BY year
ORDER BY year;

-- name: therapy_growth
-- Q: Which therapy areas are growing? Revenue per therapy area per year + YoY via LAG.
WITH t AS (
    SELECT therapy_area, year, SUM(revenue_inr) AS revenue_inr
    FROM vw_sales_monthly
    GROUP BY therapy_area, year
)
SELECT therapy_area, year,
       ROUND(revenue_inr / 1e7, 2) AS revenue_cr,
       ROUND(100.0 * (revenue_inr - LAG(revenue_inr) OVER w) / LAG(revenue_inr) OVER w, 1) AS yoy_pct
FROM t
WINDOW w AS (PARTITION BY therapy_area ORDER BY year)
ORDER BY therapy_area, year;

-- name: brand_price_volume
-- Q: Why did each brand grow? Units and average price per pack, current vs previous year.
WITH b AS (
    SELECT brand, molecule, year, SUM(units) AS units, SUM(revenue_inr) AS revenue_inr
    FROM vw_sales_monthly
    WHERE year IN (:cy, :cy - 1)
    GROUP BY brand, molecule, year
)
SELECT cy.brand, cy.molecule,
       py.units AS units_py, cy.units AS units_cy,
       py.revenue_inr AS revenue_py, cy.revenue_inr AS revenue_cy,
       py.revenue_inr / py.units AS price_py,
       cy.revenue_inr / cy.units AS price_cy
FROM b cy
JOIN b py ON py.brand = cy.brand AND py.year = cy.year - 1
WHERE cy.year = :cy;

-- name: brand_revenue_rank
-- Q: Which brands carry the revenue? Ranked brand revenue with running share (Pareto).
WITH r AS (
    SELECT brand, molecule, therapy_area, SUM(revenue_inr) AS revenue_inr
    FROM vw_sales_monthly
    WHERE year = :cy
    GROUP BY brand, molecule, therapy_area
)
SELECT brand, molecule, therapy_area,
       ROUND(revenue_inr / 1e7, 2) AS revenue_cr,
       RANK() OVER (ORDER BY revenue_inr DESC) AS revenue_rank,
       ROUND(100.0 * SUM(revenue_inr) OVER (ORDER BY revenue_inr DESC)
             / SUM(revenue_inr) OVER (), 1)    AS cumulative_share_pct
FROM r
ORDER BY revenue_rank;

-- name: zone_performance
-- Q: Which zones are growing and hitting target?
WITH z AS (
    SELECT zone, year, SUM(revenue_inr) AS revenue_inr, SUM(units) AS units, SUM(target_units) AS target
    FROM vw_sales_monthly
    GROUP BY zone, year
)
SELECT zone, year,
       ROUND(revenue_inr / 1e7, 2)                                        AS revenue_cr,
       ROUND(100.0 * (revenue_inr - LAG(revenue_inr) OVER w) / LAG(revenue_inr) OVER w, 1) AS yoy_pct,
       ROUND(100.0 * units / target, 1)                                   AS target_achievement_pct
FROM z
WINDOW w AS (PARTITION BY zone ORDER BY year)
ORDER BY zone, year;

-- name: bcg
-- Q: What has value? Market growth vs relative share per molecule (latest year).
SELECT * FROM vw_molecule_bcg;

-- name: share_shift
-- Q: Where did we gain or lose share? Own share by molecule x zone, previous vs current year.
WITH s AS (
    SELECT molecule, zone, substr(month_start, 1, 4) AS year,
           1.0 * SUM(own_units) / SUM(market_units) AS share
    FROM vw_market_share
    GROUP BY molecule, zone, year
)
SELECT cy.molecule, cy.zone,
       ROUND(100 * py.share, 1)                AS share_py_pct,
       ROUND(100 * cy.share, 1)                AS share_cy_pct,
       ROUND(100 * (cy.share - py.share), 1)   AS change_pp
FROM s cy
JOIN s py ON py.molecule = cy.molecule AND py.zone = cy.zone AND CAST(py.year AS INT) = CAST(cy.year AS INT) - 1
WHERE CAST(cy.year AS INT) = :cy
ORDER BY change_pp;

-- name: competitor_share_trend
-- Q: Who is taking share? Each company's monthly share of one molecule in one zone.
SELECT d.month_start, c.company_name,
       1.0 * SUM(m.units) / SUM(SUM(m.units)) OVER (PARTITION BY d.month_start) AS share
FROM fact_market m
JOIN dim_product p ON p.product_key = m.product_key
JOIN dim_company c ON c.company_key = p.company_key
JOIN dim_region  r ON r.region_key  = m.region_key
JOIN dim_date    d ON d.date_key    = m.date_key
WHERE p.molecule = :molecule AND r.zone = :zone
GROUP BY d.month_start, c.company_name
ORDER BY d.month_start, c.company_name;

-- name: competitor_price_position
-- Q: How are competitors positioned? Average price per pack vs share per company and molecule.
SELECT p.molecule, c.company_name,
       ROUND(SUM(m.value_inr) / SUM(m.units), 2) AS avg_price_inr,
       ROUND(100.0 * SUM(m.units) / SUM(SUM(m.units)) OVER (PARTITION BY p.molecule), 1) AS share_pct
FROM fact_market m
JOIN dim_product p ON p.product_key = m.product_key
JOIN dim_company c ON c.company_key = p.company_key
JOIN dim_date    d ON d.date_key    = m.date_key
WHERE d.year = :cy
GROUP BY p.molecule, c.company_name
ORDER BY p.molecule, share_pct DESC;

-- name: opportunity_gaps
-- Q: What might work next? Fast-growing molecule markets where own share is low.
SELECT *
FROM vw_opportunity_gaps
WHERE market_growth_pct > :min_growth AND own_share_pct < :max_share
ORDER BY units_held_by_competitors DESC;
