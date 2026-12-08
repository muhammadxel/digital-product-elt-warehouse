import os
import sys
import random
import hashlib
from datetime import datetime, timedelta
import psycopg2
from psycopg2.extras import execute_values

DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "postgres"),
    "port": os.getenv("POSTGRES_PORT", "5432"),
    "dbname": os.getenv("POSTGRES_DB", "warehouse"),
    "user": os.getenv("POSTGRES_USER", "de_user"),
    "password": os.getenv("POSTGRES_PASSWORD", "de_password"),
}

CAMPAIGNS = [
    ("CMP-META-01", "AI_Prompt_Vault_Retargeting", "Meta Ads", "ai-prompt-vault", 85.0),
    ("CMP-GOOG-02", "Data_Analytics_Toolkit_Search", "Google Ads", "da-sql-toolkit", 110.0),
    ("CMP-TIK-03", "Python_Automation_Viral_Hook", "TikTok Ads", "python-auto-pack", 65.0),
    ("CMP-ORG-04", "LinkedIn_Organic_Authority", "Organic Social", "ai-prompt-vault", 0.0),
]

PRODUCTS = {
    "ai-prompt-vault": ("Starter Template", 29.00),
    "da-sql-toolkit": ("Pro Bundle", 79.00),
    "python-auto-pack": ("Masterclass", 149.00),
}

FIRST_NAMES = ["Amina", "Chinedu", "Zainab", "Tunde", "Fatima", "Emeka", "Ibrahim", "Ngozi", "Yusuf", "Blessing"]
LAST_NAMES = ["Suleiman", "Okafor", "Bello", "Adeyemi", "Musa", "Nwosu", "Abubakar", "Eze", "Danjuma", "Balogun"]


def get_connection():
    # Fallback to localhost if running directly from Windows terminal instead of Airflow container
    cfg = DB_CONFIG.copy()
    try:
        return psycopg2.connect(**cfg)
    except psycopg2.OperationalError:
        cfg["host"] = "localhost"
        return psycopg2.connect(**cfg)


def ensure_bronze_tables(conn):
    sql_path = "/opt/airflow/sql/01_bronze_tables.sql"
    if not os.path.exists(sql_path):
        sql_path = os.path.join(os.path.dirname(__file__), "..", "sql", "01_bronze_tables.sql")
    with open(sql_path, "r", encoding="utf-8") as f:
        ddl = f.read()
    with conn.cursor() as cur:
        cur.execute(ddl)
    conn.commit()


def run_bronze_ingestion(execution_date_str: str):
    exec_date = datetime.strptime(execution_date_str, "%Y-%m-%d").date()
    # Deterministic seed per date so backfills are 100% reproducible
    seed_val = int(hashlib.md5(execution_date_str.encode()).hexdigest(), 16) % (10**8)
    rng = random.Random(seed_val)

    conn = get_connection()
    ensure_bronze_tables(conn)

    campaign_rows = []
    event_rows = []
    order_rows = []

    for cmp_id, cmp_name, channel, product_slug, base_spend in CAMPAIGNS:
        spend = round(base_spend * rng.uniform(0.8, 1.3), 2) if base_spend > 0 else 0.0
        impressions = rng.randint(2500, 12000) if spend > 0 else rng.randint(800, 3000)
        clicks = int(impressions * rng.uniform(0.018, 0.045))

        campaign_rows.append((
            exec_date, cmp_id, cmp_name, channel, product_slug, spend, impressions, clicks
        ))

        # Simulate funnel sessions from clicks (downsampled for clean local warehouse volume)
        num_sessions = max(12, clicks // 8)
        for s_idx in range(num_sessions):
            session_id = f"SES-{execution_date_str.replace('-', '')}-{cmp_id}-{s_idx:04d}"
            fname = rng.choice(FIRST_NAMES)
            lname = rng.choice(LAST_NAMES)
            # Intentional raw messiness (mixed case & whitespace) to clean in Silver layer
            raw_email = f"  {fname}.{lname}{rng.randint(1, 45)}@gmail.com ".upper() if rng.random() > 0.25 else None
            utm_val = cmp_id if rng.random() > 0.08 else None  # 8% missing UTM attribution

            base_ts = datetime.combine(exec_date, datetime.min.time()) + timedelta(
                hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
            )

            # Stage 1: Landing Page View
            event_rows.append((
                f"EVT-{session_id}-1", exec_date, session_id, raw_email,
                utm_val, channel, "landing_view", product_slug, base_ts
            ))

            # Stage 2: Lead Opt-in (~45% conversion)
            if rng.random() < 0.45:
                optin_email = raw_email or f"{fname.lower()}.{lname.lower()}{rng.randint(1, 45)}@gmail.com"
                event_rows.append((
                    f"EVT-{session_id}-2", exec_date, session_id, optin_email,
                    utm_val, channel, "lead_optin", product_slug, base_ts + timedelta(minutes=2)
                ))

                # Stage 3: Checkout Start (~40% of opt-ins)
                if rng.random() < 0.40:
                    event_rows.append((
                        f"EVT-{session_id}-3", exec_date, session_id, optin_email,
                        utm_val, channel, "checkout_start", product_slug, base_ts + timedelta(minutes=5)
                    ))

                    # Stage 4: Order Completed (~55% of checkouts)
                    if rng.random() < 0.55:
                        tier, price = PRODUCTS[product_slug]
                        discount = round(price * 0.15, 2) if rng.random() < 0.20 else 0.00
                        status = rng.choices(["paid", "refunded", "failed"], weights=[0.88, 0.05, 0.07])[0]
                        order_id = f"ORD-{execution_date_str.replace('-', '')}-{cmp_id}-{s_idx:04d}"

                        order_rows.append((
                            order_id, exec_date, session_id, optin_email, f"{fname} {lname}",
                            utm_val, product_slug, tier, price, discount, status,
                            base_ts + timedelta(minutes=7)
                        ))

    with conn.cursor() as cur:
        # Idempotent Upsert: raw_ad_campaigns
        execute_values(cur, """
            INSERT INTO bronze.raw_ad_campaigns
                (campaign_date, campaign_id, campaign_name, channel, product_promoted, ad_spend, impressions, clicks)
            VALUES %s
            ON CONFLICT (campaign_date, campaign_id) DO UPDATE SET
                campaign_name = EXCLUDED.campaign_name,
                channel = EXCLUDED.channel,
                ad_spend = EXCLUDED.ad_spend,
                impressions = EXCLUDED.impressions,
                clicks = EXCLUDED.clicks,
                ingested_at = CURRENT_TIMESTAMP;
        """, campaign_rows)

        # Idempotent Upsert: raw_funnel_events
        execute_values(cur, """
            INSERT INTO bronze.raw_funnel_events
                (event_id, event_date, session_id, visitor_email, utm_campaign, utm_source, event_type, product_slug, event_timestamp)
            VALUES %s
            ON CONFLICT (event_id) DO UPDATE SET
                visitor_email = EXCLUDED.visitor_email,
                utm_campaign = EXCLUDED.utm_campaign,
                ingested_at = CURRENT_TIMESTAMP;
        """, event_rows)

        # Idempotent Upsert: raw_orders
        execute_values(cur, """
            INSERT INTO bronze.raw_orders
                (order_id, order_date, session_id, customer_email, customer_name, utm_campaign, product_slug, product_tier, gross_amount, discount_amount, payment_status, order_timestamp)
            VALUES %s
            ON CONFLICT (order_id) DO UPDATE SET
                payment_status = EXCLUDED.payment_status,
                gross_amount = EXCLUDED.gross_amount,
                discount_amount = EXCLUDED.discount_amount,
                ingested_at = CURRENT_TIMESTAMP;
        """, order_rows)

        # Record Audit Log
        for tbl, count in [
            ("bronze.raw_ad_campaigns", len(campaign_rows)),
            ("bronze.raw_funnel_events", len(event_rows)),
            ("bronze.raw_orders", len(order_rows)),
        ]:
            run_id = f"{execution_date_str}_{tbl}"
            cur.execute("""
                INSERT INTO bronze.pipeline_audit_log (run_id, execution_date, source_table, rows_loaded, status)
                VALUES (%s, %s, %s, %s, 'SUCCESS')
                ON CONFLICT (run_id) DO UPDATE SET
                    rows_loaded = EXCLUDED.rows_loaded,
                    loaded_at = CURRENT_TIMESTAMP;
            """, (run_id, exec_date, tbl, count))

    conn.commit()
    conn.close()
    print(f"[{execution_date_str}] Bronze Ingestion Complete -> Campaigns: {len(campaign_rows)}, Events: {len(event_rows)}, Orders: {len(order_rows)}")


if __name__ == "__main__":
    target_date = sys.argv[1] if len(sys.argv) > 1 else datetime.utcnow().strftime("%Y-%m-%d")
    run_bronze_ingestion(target_date)