-- ==============================================================================
-- 1. SILVER LAYER: CLEANED, DEDUPLICATED & CONFORMED TABLES
-- ==============================================================================

CREATE TABLE IF NOT EXISTS silver.stg_ad_campaigns (
    campaign_date DATE NOT NULL,
    campaign_id VARCHAR(50) NOT NULL,
    campaign_name VARCHAR(150) NOT NULL,
    channel VARCHAR(50) NOT NULL,
    product_promoted VARCHAR(100) NOT NULL,
    ad_spend NUMERIC(10, 2) NOT NULL,
    impressions INT NOT NULL,
    clicks INT NOT NULL,
    ctr_pct NUMERIC(6, 2) NOT NULL,
    cpc NUMERIC(10, 2) NOT NULL,
    transformed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (campaign_date, campaign_id)
);

INSERT INTO silver.stg_ad_campaigns (
    campaign_date, campaign_id, campaign_name, channel, product_promoted,
    ad_spend, impressions, clicks, ctr_pct, cpc
)
SELECT
    campaign_date,
    TRIM(campaign_id),
    TRIM(campaign_name),
    TRIM(channel),
    LOWER(TRIM(product_promoted)),
    COALESCE(ad_spend, 0.00),
    COALESCE(impressions, 0),
    COALESCE(clicks, 0),
    CASE WHEN impressions > 0 THEN ROUND((clicks::NUMERIC / impressions) * 100, 2) ELSE 0.00 END,
    CASE WHEN clicks > 0 THEN ROUND(ad_spend / clicks, 2) ELSE 0.00 END
FROM bronze.raw_ad_campaigns
ON CONFLICT (campaign_date, campaign_id) DO UPDATE SET
    ad_spend = EXCLUDED.ad_spend,
    impressions = EXCLUDED.impressions,
    clicks = EXCLUDED.clicks,
    ctr_pct = EXCLUDED.ctr_pct,
    cpc = EXCLUDED.cpc,
    transformed_at = CURRENT_TIMESTAMP;


CREATE TABLE IF NOT EXISTS silver.stg_funnel_events (
    event_id VARCHAR(80) PRIMARY KEY,
    event_date DATE NOT NULL,
    session_id VARCHAR(80) NOT NULL,
    visitor_email VARCHAR(150),
    utm_campaign VARCHAR(50) NOT NULL,
    utm_source VARCHAR(50) NOT NULL,
    event_type VARCHAR(50) NOT NULL,
    product_slug VARCHAR(100) NOT NULL,
    event_timestamp TIMESTAMP NOT NULL,
    transformed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO silver.stg_funnel_events (
    event_id, event_date, session_id, visitor_email, utm_campaign,
    utm_source, event_type, product_slug, event_timestamp
)
SELECT
    TRIM(event_id),
    event_date,
    TRIM(session_id),
    NULLIF(LOWER(TRIM(visitor_email)), ''),
    COALESCE(NULLIF(TRIM(utm_campaign), ''), 'UNATTRIBUTED'),
    COALESCE(NULLIF(TRIM(utm_source), ''), 'Direct'),
    LOWER(TRIM(event_type)),
    LOWER(TRIM(product_slug)),
    event_timestamp
FROM bronze.raw_funnel_events
ON CONFLICT (event_id) DO UPDATE SET
    visitor_email = EXCLUDED.visitor_email,
    utm_campaign = EXCLUDED.utm_campaign,
    transformed_at = CURRENT_TIMESTAMP;


CREATE TABLE IF NOT EXISTS silver.stg_orders (
    order_id VARCHAR(80) PRIMARY KEY,
    order_date DATE NOT NULL,
    session_id VARCHAR(80),
    customer_email VARCHAR(150) NOT NULL,
    customer_name VARCHAR(120),
    utm_campaign VARCHAR(50) NOT NULL,
    product_slug VARCHAR(100) NOT NULL,
    product_tier VARCHAR(50),
    gross_amount NUMERIC(10, 2) NOT NULL,
    discount_amount NUMERIC(10, 2) NOT NULL,
    net_revenue NUMERIC(10, 2) NOT NULL,
    payment_status VARCHAR(30) NOT NULL,
    order_timestamp TIMESTAMP NOT NULL,
    transformed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO silver.stg_orders (
    order_id, order_date, session_id, customer_email, customer_name,
    utm_campaign, product_slug, product_tier, gross_amount,
    discount_amount, net_revenue, payment_status, order_timestamp
)
SELECT
    TRIM(order_id),
    order_date,
    TRIM(session_id),
    LOWER(TRIM(customer_email)),
    INITCAP(TRIM(customer_name)),
    COALESCE(NULLIF(TRIM(utm_campaign), ''), 'UNATTRIBUTED'),
    LOWER(TRIM(product_slug)),
    TRIM(product_tier),
    gross_amount,
    COALESCE(discount_amount, 0.00),
    CASE WHEN LOWER(TRIM(payment_status)) = 'paid'
         THEN GREATEST(gross_amount - COALESCE(discount_amount, 0.00), 0.00)
         ELSE 0.00
    END AS net_revenue,
    LOWER(TRIM(payment_status)),
    order_timestamp
FROM bronze.raw_orders
ON CONFLICT (order_id) DO UPDATE SET
    net_revenue = EXCLUDED.net_revenue,
    payment_status = EXCLUDED.payment_status,
    transformed_at = CURRENT_TIMESTAMP;


-- ==============================================================================
-- 2. GOLD LAYER: BUSINESS-READY ANALYTICS & FUNNEL MARTS
-- ==============================================================================

-- Mart 1: Daily Campaign ROI, CPA & ROAS
DROP TABLE IF EXISTS gold.mart_daily_campaign_performance;
CREATE TABLE gold.mart_daily_campaign_performance AS
WITH daily_leads AS (
    SELECT
        event_date,
        utm_campaign,
        COUNT(DISTINCT CASE WHEN event_type = 'landing_view' THEN session_id END) AS landing_views,
        COUNT(DISTINCT CASE WHEN event_type = 'lead_optin' THEN session_id END) AS optins,
        COUNT(DISTINCT CASE WHEN event_type = 'checkout_start' THEN session_id END) AS checkouts
    FROM silver.stg_funnel_events
    GROUP BY event_date, utm_campaign
),
daily_sales AS (
    SELECT
        order_date,
        utm_campaign,
        COUNT(DISTINCT CASE WHEN payment_status = 'paid' THEN order_id END) AS paid_orders,
        COUNT(DISTINCT CASE WHEN payment_status = 'refunded' THEN order_id END) AS refunded_orders,
        SUM(net_revenue) AS net_revenue
    FROM silver.stg_orders
    GROUP BY order_date, utm_campaign
)
SELECT
    c.campaign_date,
    c.campaign_id,
    c.campaign_name,
    c.channel,
    c.product_promoted,
    c.ad_spend,
    c.impressions,
    c.clicks,
    c.ctr_pct,
    COALESCE(l.landing_views, 0) AS landing_views,
    COALESCE(l.optins, 0) AS optins,
    COALESCE(l.checkouts, 0) AS checkouts,
    COALESCE(s.paid_orders, 0) AS paid_orders,
    COALESCE(s.refunded_orders, 0) AS refunded_orders,
    COALESCE(s.net_revenue, 0.00) AS net_revenue,
    CASE WHEN COALESCE(s.paid_orders, 0) > 0
         THEN ROUND(c.ad_spend / s.paid_orders, 2)
         ELSE 0.00
    END AS cpa,
    CASE WHEN c.ad_spend > 0
         THEN ROUND(COALESCE(s.net_revenue, 0.00) / c.ad_spend, 2)
         ELSE NULL
    END AS roas
FROM silver.stg_ad_campaigns c
LEFT JOIN daily_leads l
    ON c.campaign_date = l.event_date AND c.campaign_id = l.utm_campaign
LEFT JOIN daily_sales s
    ON c.campaign_date = s.order_date AND c.campaign_id = s.utm_campaign;


-- Mart 2: Daily Funnel Conversion Rates by Channel
DROP TABLE IF EXISTS gold.mart_funnel_conversion;
CREATE TABLE gold.mart_funnel_conversion AS
WITH funnel_counts AS (
    SELECT
        e.event_date,
        e.utm_source AS channel,
        COUNT(DISTINCT CASE WHEN e.event_type = 'landing_view' THEN e.session_id END) AS views,
        COUNT(DISTINCT CASE WHEN e.event_type = 'lead_optin' THEN e.session_id END) AS optins,
        COUNT(DISTINCT CASE WHEN e.event_type = 'checkout_start' THEN e.session_id END) AS checkouts
    FROM silver.stg_funnel_events e
    GROUP BY e.event_date, e.utm_source
),
order_counts AS (
    SELECT
        o.order_date,
        COALESCE(c.channel, 'Direct') AS channel,
        COUNT(DISTINCT CASE WHEN o.payment_status = 'paid' THEN o.order_id END) AS paid_orders,
        SUM(o.net_revenue) AS revenue
    FROM silver.stg_orders o
    LEFT JOIN (SELECT DISTINCT campaign_id, channel FROM silver.stg_ad_campaigns) c
        ON o.utm_campaign = c.campaign_id
    GROUP BY o.order_date, COALESCE(c.channel, 'Direct')
)
SELECT
    f.event_date,
    f.channel,
    f.views,
    f.optins,
    f.checkouts,
    COALESCE(o.paid_orders, 0) AS paid_orders,
    COALESCE(o.revenue, 0.00) AS revenue,
    CASE WHEN f.views > 0 THEN ROUND((f.optins::NUMERIC / f.views) * 100, 1) ELSE 0 END AS view_to_optin_pct,
    CASE WHEN f.optins > 0 THEN ROUND((f.checkouts::NUMERIC / f.optins) * 100, 1) ELSE 0 END AS optin_to_checkout_pct,
    CASE WHEN f.checkouts > 0 THEN ROUND((COALESCE(o.paid_orders, 0)::NUMERIC / f.checkouts) * 100, 1) ELSE 0 END AS checkout_to_paid_pct
FROM funnel_counts f
LEFT JOIN order_counts o
    ON f.event_date = o.order_date AND f.channel = o.channel;


-- Mart 3: Customer Lifetime Value & Repeat Buyer Cohorts
DROP TABLE IF EXISTS gold.mart_customer_ltv;
CREATE TABLE gold.mart_customer_ltv AS
SELECT
    customer_email,
    MAX(customer_name) AS customer_name,
    MIN(order_date) AS first_order_date,
    MAX(order_date) AS last_order_date,
    COUNT(DISTINCT CASE WHEN payment_status = 'paid' THEN order_id END) AS total_paid_orders,
    SUM(net_revenue) AS lifetime_net_revenue,
    CASE
        WHEN COUNT(DISTINCT CASE WHEN payment_status = 'paid' THEN order_id END) >= 2 THEN 'Repeat Buyer'
        WHEN COUNT(DISTINCT CASE WHEN payment_status = 'paid' THEN order_id END) = 1 THEN 'One-Time Buyer'
        ELSE 'Non-Converted / Refunded'
    END AS buyer_segment
FROM silver.stg_orders
GROUP BY customer_email;