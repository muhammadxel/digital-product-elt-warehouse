-- Raw Campaign & Ad Spend Telemetry (Meta Ads, Google Ads, TikTok, Organic)
CREATE TABLE IF NOT EXISTS bronze.raw_ad_campaigns (
    campaign_date DATE NOT NULL,
    campaign_id VARCHAR(50) NOT NULL,
    campaign_name VARCHAR(150),
    channel VARCHAR(50),
    product_promoted VARCHAR(100),
    ad_spend NUMERIC(10, 2),
    impressions INT,
    clicks INT,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (campaign_date, campaign_id)
);

-- Raw Website / Landing Page Funnel Events (Page views, Opt-ins, Checkout starts)
CREATE TABLE IF NOT EXISTS bronze.raw_funnel_events (
    event_id VARCHAR(80) PRIMARY KEY,
    event_date DATE NOT NULL,
    session_id VARCHAR(80) NOT NULL,
    visitor_email VARCHAR(150),
    utm_campaign VARCHAR(50),
    utm_source VARCHAR(50),
    event_type VARCHAR(50), -- 'landing_view', 'lead_optin', 'checkout_start'
    product_slug VARCHAR(100),
    event_timestamp TIMESTAMP NOT NULL,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Raw Checkout & Digital Product Orders (Stripe / Paystack / Gumroad style)
CREATE TABLE IF NOT EXISTS bronze.raw_orders (
    order_id VARCHAR(80) PRIMARY KEY,
    order_date DATE NOT NULL,
    session_id VARCHAR(80),
    customer_email VARCHAR(150) NOT NULL,
    customer_name VARCHAR(120),
    utm_campaign VARCHAR(50),
    product_slug VARCHAR(100) NOT NULL,
    product_tier VARCHAR(50), -- 'Starter Template', 'Pro Bundle', 'Masterclass'
    gross_amount NUMERIC(10, 2) NOT NULL,
    discount_amount NUMERIC(10, 2) DEFAULT 0.00,
    payment_status VARCHAR(30) NOT NULL, -- 'paid', 'refunded', 'failed'
    order_timestamp TIMESTAMP NOT NULL,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);