import os
import psycopg2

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


def run_transformations():
    conn = get_connection()
    sql_path = "/opt/airflow/sql/02_silver_gold_transform.sql"
    if not os.path.exists(sql_path):
        sql_path = os.path.join(os.path.dirname(__file__), "..", "sql", "02_silver_gold_transform.sql")

    with open(sql_path, "r", encoding="utf-8") as f:
        transform_sql = f.read()

    with conn.cursor() as cur:
        cur.execute(transform_sql)
    conn.commit()
    conn.close()
    print("Silver & Gold SQL transformations completed successfully.")


def run_data_quality_checks():
    conn = get_connection()
    checks = [
        ("Silver Campaigns Not Empty", "SELECT COUNT(*) FROM silver.stg_ad_campaigns;", lambda c: c > 0),
        ("Silver Orders Not Empty", "SELECT COUNT(*) FROM silver.stg_orders;", lambda c: c > 0),
        ("No Null Customer Emails in Silver", "SELECT COUNT(*) FROM silver.stg_orders WHERE customer_email IS NULL OR customer_email = '';", lambda c: c == 0),
        ("No Negative Net Revenue", "SELECT COUNT(*) FROM silver.stg_orders WHERE net_revenue < 0;", lambda c: c == 0),
        ("No Negative Ad Spend", "SELECT COUNT(*) FROM silver.stg_ad_campaigns WHERE ad_spend < 0;", lambda c: c == 0),
        ("Gold Campaign Mart Populated", "SELECT COUNT(*) FROM gold.mart_daily_campaign_performance;", lambda c: c > 0),
    ]

    with conn.cursor() as cur:
        for check_name, query, assertion in checks:
            cur.execute(query)
            result = cur.fetchone()[0]
            if not assertion(result):
                conn.close()
                raise ValueError(f"DATA QUALITY CHECK FAILED: {check_name} (Got: {result})")
            print(f"[PASS] {check_name} -> {result}")

    conn.close()
    print("All Silver & Gold Data Quality Gates passed!")


if __name__ == "__main__":
    run_transformations()
    run_data_quality_checks()