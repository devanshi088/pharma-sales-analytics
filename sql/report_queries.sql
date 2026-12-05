-- Named queries for src/monthly_report.py. Parameters: :month (YYYY-MM-01), :ly (same month last year),
-- :pm (previous month), :ytd_start / :ly_ytd_start (Jan 1 of this / last year).

-- name: kpi_month
-- Headline KPIs for the report month and the same month last year.
SELECT month_start,
       SUM(revenue_inr)                                 AS revenue_inr,
       SUM(units)                                       AS units,
       ROUND(100.0 * SUM(units) / SUM(target_units), 1) AS target_achievement_pct
FROM vw_sales_monthly
WHERE month_start IN (:month, :ly)
GROUP BY month_start;

-- name: kpi_ytd
-- Year-to-date revenue, this year vs last year, through the same month.
SELECT 'cy' AS period, SUM(revenue_inr) AS revenue_inr FROM vw_sales_monthly
WHERE month_start BETWEEN :ytd_start AND :month
UNION ALL
SELECT 'ly', SUM(revenue_inr) FROM vw_sales_monthly
WHERE month_start BETWEEN :ly_ytd_start AND :ly;

-- name: share_month
-- Overall own market share (units) this month, previous month, same month last year.
SELECT month_start, 1.0 * SUM(own_units) / SUM(market_units) AS share
FROM vw_market_share
WHERE month_start IN (:month, :pm, :ly)
GROUP BY month_start;

-- name: brands
-- Brand table for the month: revenue vs last year, target achievement.
SELECT brand, molecule, therapy_area,
       SUM(CASE WHEN month_start = :month THEN revenue_inr END) AS revenue_inr,
       SUM(CASE WHEN month_start = :ly    THEN revenue_inr END) AS revenue_ly_inr,
       ROUND(100.0 * (SUM(CASE WHEN month_start = :month THEN revenue_inr END)
                    / SUM(CASE WHEN month_start = :ly THEN revenue_inr END) - 1), 1) AS yoy_pct,
       ROUND(100.0 * SUM(CASE WHEN month_start = :month THEN units END)
                   / SUM(CASE WHEN month_start = :month THEN target_units END), 1) AS target_achievement_pct
FROM vw_sales_monthly
WHERE month_start IN (:month, :ly)
GROUP BY brand, molecule, therapy_area
ORDER BY revenue_inr DESC;

-- name: zones
-- Zone revenue, growth and target achievement for the month.
SELECT zone,
       SUM(CASE WHEN month_start = :month THEN revenue_inr END) AS revenue_inr,
       ROUND(100.0 * (SUM(CASE WHEN month_start = :month THEN revenue_inr END)
                    / SUM(CASE WHEN month_start = :ly THEN revenue_inr END) - 1), 1) AS yoy_pct,
       ROUND(100.0 * SUM(CASE WHEN month_start = :month THEN units END)
                   / SUM(CASE WHEN month_start = :month THEN target_units END), 1) AS target_achievement_pct
FROM vw_sales_monthly
WHERE month_start IN (:month, :ly)
GROUP BY zone
ORDER BY zone;

-- name: hqs
-- HQ target achievement for the month, weakest first.
SELECT zone, state, hq,
       SUM(revenue_inr) AS revenue_inr,
       ROUND(100.0 * SUM(units) / SUM(target_units), 1) AS target_achievement_pct
FROM vw_sales_monthly
WHERE month_start = :month
GROUP BY zone, state, hq
ORDER BY target_achievement_pct;

-- name: share_changes
-- Own share by molecule x zone: this month vs same month last year, in percentage points.
SELECT cm.molecule, cm.zone,
       ROUND(100 * cm.own_share, 1)                    AS share_pct,
       ROUND(100 * ly.own_share, 1)                    AS share_ly_pct,
       ROUND(100 * (cm.own_share - ly.own_share), 1)   AS change_pp
FROM vw_market_share cm
JOIN vw_market_share ly ON ly.molecule = cm.molecule AND ly.zone = cm.zone AND ly.month_start = :ly
WHERE cm.month_start = :month
ORDER BY change_pp;

-- name: trend_24m
-- Monthly revenue for the last 24 months up to the report month (for the trend chart).
SELECT month_start, SUM(revenue_inr) AS revenue_inr
FROM vw_sales_monthly
WHERE month_start <= :month
GROUP BY month_start
ORDER BY month_start DESC
LIMIT 24;
