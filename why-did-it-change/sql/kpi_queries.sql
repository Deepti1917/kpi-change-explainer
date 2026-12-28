-- SQL queries for "Why Did the Number Change?"
-- Note: Multiply by 1.0 in every ratio to avoid SQLite integer division.

-- name: quarterly_yoy_comparison
-- Compare two chosen periods (period_a vs period_b) for each vertical.
-- Returns Period A, Period B, absolute change, and % change for GMV, NSV, EBITDA (INR cr),
-- Conversion Rate (%), and implied GMV from Orders x AOV.
WITH base AS (
    SELECT
        brand,
        vertical,
        period,
        gmv_cr,
        nsv_cr,
        visits_mn,
        orders_mn,
        aov_inr,
        ebitda_pct,
        ROUND(nsv_cr * (ebitda_pct / 100.0), 2) AS ebitda_cr,
        ROUND(100.0 * orders_mn / NULLIF(visits_mn, 0), 2) AS conversion_pct,
        ROUND((orders_mn * aov_inr) / 10.0, 2) AS implied_gmv_cr
    FROM quarterly_metrics
    WHERE period IN (:period_a, :period_b)
),
paired AS (
    SELECT
        brand,
        vertical,
        CASE WHEN period = :period_a THEN 1 ELSE 2 END AS period_order,
        period,
        gmv_cr,
        nsv_cr,
        visits_mn,
        orders_mn,
        aov_inr,
        ebitda_pct,
        ebitda_cr,
        conversion_pct,
        implied_gmv_cr
    FROM base
),
with_lag AS (
    SELECT
        brand,
        vertical,
        LAG(period) OVER (PARTITION BY brand, vertical ORDER BY period_order) AS period_a,
        period AS period_b,
        LAG(gmv_cr) OVER (PARTITION BY brand, vertical ORDER BY period_order) AS gmv_a,
        gmv_cr AS gmv_b,
        LAG(nsv_cr) OVER (PARTITION BY brand, vertical ORDER BY period_order) AS nsv_a,
        nsv_cr AS nsv_b,
        LAG(ebitda_cr) OVER (PARTITION BY brand, vertical ORDER BY period_order) AS ebitda_a,
        ebitda_cr AS ebitda_b,
        LAG(conversion_pct) OVER (PARTITION BY brand, vertical ORDER BY period_order) AS conv_pct_a,
        conversion_pct AS conv_pct_b,
        LAG(aov_inr) OVER (PARTITION BY brand, vertical ORDER BY period_order) AS aov_a,
        aov_inr AS aov_b
    FROM paired
)
SELECT
    brand,
    vertical,
    period_a,
    period_b,
    gmv_a,
    gmv_b,
    ROUND(gmv_b - gmv_a, 2) AS gmv_change,
    ROUND(100.0 * (gmv_b - gmv_a) / NULLIF(gmv_a, 0), 2) AS gmv_pct_change,
    nsv_a,
    nsv_b,
    ROUND(nsv_b - nsv_a, 2) AS nsv_change,
    ROUND(100.0 * (nsv_b - nsv_a) / NULLIF(nsv_a, 0), 2) AS nsv_pct_change,
    ebitda_a,
    ebitda_b,
    ROUND(ebitda_b - ebitda_a, 2) AS ebitda_change,
    conv_pct_a,
    conv_pct_b,
    ROUND(conv_pct_b - conv_pct_a, 2) AS conv_pp_change,
    aov_a,
    aov_b,
    ROUND(aov_b - aov_a, 2) AS aov_change,
    ROUND(100.0 * (aov_b - aov_a) / NULLIF(aov_a, 0), 2) AS aov_pct_change
FROM with_lag
WHERE period_a IS NOT NULL
ORDER BY vertical;

-- name: quarterly_totals_comparison
-- Compare total company GMV, NSV, and EBITDA (sum across all verticals) between period_a and period_b.
WITH totals AS (
    SELECT
        period,
        CASE WHEN period = :period_a THEN 1 ELSE 2 END AS period_order,
        SUM(gmv_cr) AS total_gmv_cr,
        SUM(nsv_cr) AS total_nsv_cr,
        ROUND(SUM(nsv_cr * (ebitda_pct / 100.0)), 2) AS total_ebitda_cr
    FROM quarterly_metrics
    WHERE period IN (:period_a, :period_b)
    GROUP BY period
),
with_lag AS (
    SELECT
        LAG(period) OVER (ORDER BY period_order) AS period_a,
        period AS period_b,
        LAG(total_gmv_cr) OVER (ORDER BY period_order) AS gmv_a,
        total_gmv_cr AS gmv_b,
        LAG(total_nsv_cr) OVER (ORDER BY period_order) AS nsv_a,
        total_nsv_cr AS nsv_b,
        LAG(total_ebitda_cr) OVER (ORDER BY period_order) AS ebitda_a,
        total_ebitda_cr AS ebitda_b
    FROM totals
)
SELECT
    period_a,
    period_b,
    gmv_a,
    gmv_b,
    ROUND(gmv_b - gmv_a, 2) AS gmv_change,
    ROUND(100.0 * (gmv_b - gmv_a) / NULLIF(gmv_a, 0), 2) AS gmv_pct_change,
    nsv_a,
    nsv_b,
    ROUND(nsv_b - nsv_a, 2) AS nsv_change,
    ROUND(100.0 * (nsv_b - nsv_a) / NULLIF(nsv_a, 0), 2) AS nsv_pct_change,
    ebitda_a,
    ebitda_b,
    ROUND(ebitda_b - ebitda_a, 2) AS ebitda_change
FROM with_lag
WHERE period_a IS NOT NULL;

-- name: orders_aov_reconciliation
-- Compare reported GMV with implied GMV (Orders x AOV / 10, converting INR mn to INR cr).
SELECT
    brand,
    vertical,
    period,
    gmv_cr,
    orders_mn,
    aov_inr,
    ROUND((orders_mn * aov_inr) / 10.0, 2) AS implied_gmv_cr,
    ROUND(gmv_cr - (orders_mn * aov_inr) / 10.0, 2) AS gap_cr,
    ROUND(100.0 * ((orders_mn * aov_inr) / 10.0 - gmv_cr) / NULLIF(gmv_cr, 0), 2) AS gap_pct
FROM quarterly_metrics
WHERE orders_mn IS NOT NULL AND aov_inr IS NOT NULL
ORDER BY period, vertical;

-- name: scenario_vertical_mom
-- Compare two months (month_a vs month_b) by brand_vertical on synthetic transactions.
-- Shows Orders, Gross Sales, Discount %, Return Rate, Net Revenue, and Gross Margin %
-- (removes revenue for all returns; keeps COGS for Damaged returns only).
WITH monthly AS (
    SELECT
        SUBSTR(order_date, 1, 7) AS month,
        brand_vertical,
        COUNT(*) AS orders,
        SUM(list_price * quantity) AS gross_sales,
        SUM(discount_amt) AS discount_amt,
        SUM((list_price * quantity - discount_amt) * is_returned) AS returned_net_amt,
        SUM((list_price * quantity - discount_amt) * (1 - is_returned)) AS net_revenue,
        SUM(
            CASE
                WHEN is_returned = 0 OR return_reason = 'Damaged'
                THEN unit_cost * quantity
                ELSE 0
            END
        ) AS cogs,
        SUM(is_returned) AS returned_orders
    FROM transactions
    WHERE SUBSTR(order_date, 1, 7) IN (:month_a, :month_b)
    GROUP BY month, brand_vertical
),
with_lag AS (
    SELECT
        brand_vertical,
        LAG(month) OVER (PARTITION BY brand_vertical ORDER BY month) AS period_a,
        month AS period_b,
        LAG(orders) OVER (PARTITION BY brand_vertical ORDER BY month) AS orders_a,
        orders AS orders_b,
        LAG(gross_sales) OVER (PARTITION BY brand_vertical ORDER BY month) AS gross_a,
        gross_sales AS gross_b,
        LAG(100.0 * discount_amt / NULLIF(gross_sales, 0)) OVER (PARTITION BY brand_vertical ORDER BY month) AS disc_pct_a,
        100.0 * discount_amt / NULLIF(gross_sales, 0) AS disc_pct_b,
        LAG(100.0 * returned_orders / NULLIF(orders, 0)) OVER (PARTITION BY brand_vertical ORDER BY month) AS return_rate_a,
        100.0 * returned_orders / NULLIF(orders, 0) AS return_rate_b,
        LAG(net_revenue) OVER (PARTITION BY brand_vertical ORDER BY month) AS net_rev_a,
        net_revenue AS net_rev_b,
        LAG(100.0 * (net_revenue - cogs) / NULLIF(net_revenue, 0)) OVER (PARTITION BY brand_vertical ORDER BY month) AS gm_pct_a,
        100.0 * (net_revenue - cogs) / NULLIF(net_revenue, 0) AS gm_pct_b
    FROM monthly
)
SELECT
    brand_vertical,
    period_a,
    period_b,
    orders_a,
    orders_b,
    ROUND(100.0 * (orders_b - orders_a) / NULLIF(orders_a, 0), 2) AS orders_pct_change,
    ROUND(gross_a, 2) AS gross_a,
    ROUND(gross_b, 2) AS gross_b,
    ROUND(disc_pct_a, 2) AS disc_pct_a,
    ROUND(disc_pct_b, 2) AS disc_pct_b,
    ROUND(return_rate_a, 2) AS return_rate_a,
    ROUND(return_rate_b, 2) AS return_rate_b,
    ROUND(net_rev_a, 2) AS net_rev_a,
    ROUND(net_rev_b, 2) AS net_rev_b,
    ROUND(net_rev_b - net_rev_a, 2) AS net_rev_change,
    ROUND(gm_pct_a, 2) AS gm_pct_a,
    ROUND(gm_pct_b, 2) AS gm_pct_b,
    ROUND(gm_pct_b - gm_pct_a, 2) AS gm_pp_change
FROM with_lag
WHERE period_a IS NOT NULL
ORDER BY brand_vertical;

-- name: skincare_serums_replenishment
-- Track Scenario 2: Skincare Serums growth via Returning Customer Share and Bundle Attachment Rate.
SELECT
    SUBSTR(order_date, 1, 7) AS month,
    COUNT(*) AS orders,
    ROUND(SUM((list_price * quantity - discount_amt) * (1 - is_returned)), 2) AS net_revenue,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN customer_type = 'Returning' THEN customer_id END)
        / NULLIF(COUNT(DISTINCT customer_id), 0),
        2
    ) AS returning_customer_share_pct,
    ROUND(100.0 * SUM(is_bundle) / NULLIF(COUNT(*), 0), 2) AS bundle_attachment_pct
FROM transactions
WHERE brand_vertical = 'Skincare' AND category = 'Serums'
GROUP BY month
ORDER BY month;

-- name: return_reason_breakdown
-- Break down returned orders and lost net revenue by vertical and return reason for a given month pair.
SELECT
    SUBSTR(order_date, 1, 7) AS month,
    brand_vertical,
    return_reason,
    COUNT(*) AS returned_orders,
    ROUND(SUM(list_price * quantity - discount_amt), 2) AS returned_net_amt
FROM transactions
WHERE is_returned = 1 AND SUBSTR(order_date, 1, 7) IN (:month_a, :month_b)
GROUP BY month, brand_vertical, return_reason
ORDER BY month, brand_vertical, returned_orders DESC;

