import os
import sys
import json
import time
from datetime import datetime
import psycopg2
from google import genai

DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "postgres"),
    "port": os.getenv("POSTGRES_PORT", "5432"),
    "dbname": os.getenv("POSTGRES_DB", "warehouse"),
    "user": os.getenv("POSTGRES_USER", "de_user"),
    "password": os.getenv("POSTGRES_PASSWORD", "de_password"),
}


def get_connection():
    cfg = DB_CONFIG.copy()
    try:
        return psycopg2.connect(**cfg)
    except psycopg2.OperationalError:
        cfg["host"] = "localhost"
        return psycopg2.connect(**cfg)


def ensure_briefing_table(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS gold.ai_daily_briefings (
                briefing_date DATE PRIMARY KEY,
                total_spend NUMERIC(10, 2),
                total_revenue NUMERIC(10, 2),
                overall_roas NUMERIC(6, 2),
                top_channel VARCHAR(80),
                metrics_snapshot JSONB,
                executive_brief TEXT NOT NULL,
                model_used VARCHAR(80),
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.commit()


def fetch_daily_metrics(conn, target_date_str: str) -> dict:
    with conn.cursor() as cur:
        # Campaign performance for target_date
        cur.execute("""
            SELECT channel, product_promoted, ad_spend, optins, paid_orders, net_revenue, cpa, roas
            FROM gold.mart_daily_campaign_performance
            WHERE campaign_date = %s
            ORDER BY net_revenue DESC;
        """, (target_date_str,))
        campaigns = [
            {
                "channel": r[0],
                "product": r[1],
                "ad_spend": float(r[2]),
                "optins": int(r[3]),
                "paid_orders": int(r[4]),
                "net_revenue": float(r[5]),
                "cpa": float(r[6]),
                "roas": float(r[7]) if r[7] is not None else None,
            }
            for r in cur.fetchall()
        ]

        # Funnel conversion rates for target_date
        cur.execute("""
            SELECT channel, views, optins, checkouts, paid_orders, view_to_optin_pct, optin_to_checkout_pct, checkout_to_paid_pct
            FROM gold.mart_funnel_conversion
            WHERE event_date = %s
            ORDER BY views DESC;
        """, (target_date_str,))
        funnels = [
            {
                "channel": r[0],
                "views": int(r[1]),
                "optins": int(r[2]),
                "checkouts": int(r[3]),
                "paid_orders": int(r[4]),
                "view_to_optin_pct": float(r[5]),
                "optin_to_checkout_pct": float(r[6]),
                "checkout_to_paid_pct": float(r[7]),
            }
            for r in cur.fetchall()
        ]

    total_spend = round(sum(c["ad_spend"] for c in campaigns), 2)
    total_revenue = round(sum(c["net_revenue"] for c in campaigns), 2)
    overall_roas = round(total_revenue / total_spend, 2) if total_spend > 0 else 0.0
    top_channel = campaigns[0]["channel"] if campaigns else "N/A"

    return {
        "date": target_date_str,
        "total_spend": total_spend,
        "total_revenue": total_revenue,
        "overall_roas": overall_roas,
        "top_channel": top_channel,
        "campaigns": campaigns,
        "funnels": funnels,
    }


def call_gemini_briefing(metrics: dict) -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_actual_gemini_api_key_here":
        fallback = (
            f"Executive Summary ({metrics['date']}): Total Ad Spend ${metrics['total_spend']:.2f} "
            f"generated ${metrics['total_revenue']:.2f} Net Revenue ({metrics['overall_roas']}x ROAS). "
            f"Top revenue channel: {metrics['top_channel']}. (Set valid GEMINI_API_KEY in .env for full AI narrative)."
        )
        return fallback, "rule-based-fallback"

    client = genai.Client(api_key=api_key)
    prompt = f"""
You are a Senior Growth & Revenue Data Analyst advising the founder of a digital product business.
Analyze the verified Gold Data Warehouse metrics below for {metrics['date']} and write a sharp, actionable Executive Growth Briefing.

WAREHOUSE METRICS SNAPSHOT:
{json.dumps(metrics, indent=2)}

Format your response strictly into 3 concise sections:
1. **Daily Revenue & ROAS Headline** (2 sentences summarizing total spend, net revenue, overall ROAS, and standout channel)
2. **Funnel Leak & Spend Anomaly Alert** (Identify which channel had high ad spend with zero/low conversions, or where visitors dropped off between opt-in, checkout, and payment)
3. **3 Concrete Action Items for Tomorrow** (Specific budget reallocation, ad creative, or checkout optimization steps grounded in the exact numbers)
"""

    preferred_models = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.5-flash",
    ]
    last_error = ""
    for model_name in preferred_models:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
            )
            return response.text.strip(), model_name
        except Exception as e:
            last_error = str(e)
            time.sleep(1)

    fallback = (
        f"Automated Summary ({metrics['date']}): Spend ${metrics['total_spend']:.2f} | "
        f"Revenue ${metrics['total_revenue']:.2f} | ROAS {metrics['overall_roas']}x | "
        f"Top Channel: {metrics['top_channel']}. (Gemini API temporarily unavailable: {last_error[:120]})"
    )
    return fallback, "fallback-after-retry"


def run_ai_briefing(target_date_str: str):
    conn = get_connection()
    ensure_briefing_table(conn)
    metrics = fetch_daily_metrics(conn, target_date_str)
    brief_text, model_used = call_gemini_briefing(metrics)

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO gold.ai_daily_briefings (
                briefing_date, total_spend, total_revenue, overall_roas,
                top_channel, metrics_snapshot, executive_brief, model_used
            )
            VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)
            ON CONFLICT (briefing_date) DO UPDATE SET
                total_spend = EXCLUDED.total_spend,
                total_revenue = EXCLUDED.total_revenue,
                overall_roas = EXCLUDED.overall_roas,
                top_channel = EXCLUDED.top_channel,
                metrics_snapshot = EXCLUDED.metrics_snapshot,
                executive_brief = EXCLUDED.executive_brief,
                model_used = EXCLUDED.model_used,
                generated_at = CURRENT_TIMESTAMP;
        """, (
            target_date_str,
            metrics["total_spend"],
            metrics["total_revenue"],
            metrics["overall_roas"],
            metrics["top_channel"],
            json.dumps(metrics),
            brief_text,
            model_used,
        ))
    conn.commit()
    conn.close()
    print(f"[{target_date_str}] AI Executive Briefing stored in gold.ai_daily_briefings (Model: {model_used})")
    print("-" * 60)
    print(brief_text)


if __name__ == "__main__":
    target_date = sys.argv[1] if len(sys.argv) > 1 else datetime.utcnow().strftime("%Y-%m-%d")
    run_ai_briefing(target_date)