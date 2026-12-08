import os
import pandas as pd
import psycopg2
import streamlit as st

st.set_page_config(
    page_title="Digital Product Revenue & Growth Warehouse",
    page_icon="📊",
    layout="wide",
)

DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "postgres"),
    "port": os.getenv("POSTGRES_PORT", "5432"),
    "dbname": os.getenv("POSTGRES_DB", "warehouse"),
    "user": os.getenv("POSTGRES_USER", "de_user"),
    "password": os.getenv("POSTGRES_PASSWORD", "de_password"),
}


@st.cache_data(ttl=60)
def load_table(query: str) -> pd.DataFrame:
    cfg = DB_CONFIG.copy()
    try:
        conn = psycopg2.connect(**cfg)
    except psycopg2.OperationalError:
        cfg["host"] = "localhost"
        conn = psycopg2.connect(**cfg)
    df = pd.read_sql(query, conn)
    conn.close()
    return df


st.title("📊 Digital Product Marketing & Revenue Warehouse")
st.caption("Powered by Docker, Apache Airflow, PostgreSQL (Bronze → Silver → Gold) & Google Gemini AI")

if st.sidebar.button("🔄 Refresh Warehouse Data"):
    st.cache_data.clear()
    st.rerun()

try:
    campaigns_df = load_table(
        "SELECT * FROM gold.mart_daily_campaign_performance ORDER BY campaign_date DESC, net_revenue DESC;"
    )
    funnel_df = load_table(
        "SELECT * FROM gold.mart_funnel_conversion ORDER BY event_date DESC, views DESC;"
    )
    ltv_df = load_table(
        "SELECT * FROM gold.mart_customer_ltv ORDER BY lifetime_net_revenue DESC;"
    )
    briefs_df = load_table(
        "SELECT * FROM gold.ai_daily_briefings ORDER BY briefing_date DESC;"
    )
except Exception as e:
    st.error(f"Could not connect to Gold Warehouse tables. Run the Airflow DAG first. Details: {e}")
    st.stop()

available_dates = sorted(campaigns_df["campaign_date"].unique(), reverse=True)
selected_date = st.sidebar.selectbox("Select Partition Date", available_dates)

day_cmp = campaigns_df[campaigns_df["campaign_date"] == selected_date]
day_fnl = funnel_df[funnel_df["event_date"] == selected_date]

# Top KPI Row
total_spend = float(day_cmp["ad_spend"].sum())
total_rev = float(day_cmp["net_revenue"].sum())
total_orders = int(day_cmp["paid_orders"].sum())
roas = (total_rev / total_spend) if total_spend > 0 else 0.0

c1, c2, c3, c4 = st.columns(4)
c1.metric("Daily Ad Spend", f"${total_spend:,.2f}")
c2.metric("Daily Net Revenue", f"${total_rev:,.2f}")
c3.metric("Blended ROAS", f"{roas:.2f}x")
c4.metric("Paid Orders", f"{total_orders}")

st.divider()

# AI Executive Briefing Section
st.subheader(f"🤖 Gemini AI Executive Growth Briefing ({selected_date})")
day_brief = briefs_df[briefs_df["briefing_date"] == selected_date]
if not day_brief.empty:
    row = day_brief.iloc[0]
    st.info(f"**Model:** `{row['model_used']}` | **Top Channel:** `{row['top_channel']}`")
    st.markdown(row["executive_brief"])
else:
    st.warning("No AI briefing stored for this date yet. Trigger `generate_ai_briefing` in Airflow.")

st.divider()

# Gold Marts Tabs
tab1, tab2, tab3 = st.tabs([
    "📈 Campaign ROI & ROAS",
    "🔻 Funnel Conversion Rates",
    "💎 Buyer Cohorts & LTV",
])

with tab1:
    st.dataframe(day_cmp, use_container_width=True, hide_index=True)

with tab2:
    st.dataframe(day_fnl, use_container_width=True, hide_index=True)

with tab3:
    seg_summary = (
        ltv_df.groupby("buyer_segment", as_index=False)
        .agg(customers=("customer_email", "count"), total_revenue=("lifetime_net_revenue", "sum"))
    )
    col_a, col_b = st.columns([1, 2])
    with col_a:
        st.markdown("**Buyer Segment Breakdown**")
        st.dataframe(seg_summary, use_container_width=True, hide_index=True)
    with col_b:
        st.markdown("**Top Customers by Net LTV**")
        st.dataframe(ltv_df.head(20), use_container_width=True, hide_index=True)