# 🏗️ Digital Product Marketing & Revenue ELT Warehouse + AI Briefings

An end-to-end, containerized **Data Engineering & Applied AI pipeline** built with **Docker Compose, Apache Airflow, PostgreSQL (Medallion Architecture), and Google Gemini**. It ingests raw ad spend, UTM funnel telemetry, and checkout transactions, enforces SQL data quality gates, models revenue/ROAS marts, and generates daily executive growth briefings.

## 🗺️ System Architecture (Medallion ELT Pipeline)

![Digital Product ELT Warehouse Architecture](./architecture_diagram.png.jpeg)

```mermaid
flowchart LR
    A[Raw Ad Spend, UTM Events & Orders] -->|Python Idempotent Upserts| B[(PostgreSQL: Bronze Layer)]
    B -->|SQL Normalization & Deduplication| C[(PostgreSQL: Silver Layer)]
    C -->|CTEs & Window Aggregations| D[(PostgreSQL: Gold Marts)]
    D -->|Automated DQ Assertions| E{Quality Gate}
    E -->|Pass| F[Gemini AI Growth Strategist]
    F -->|Auditable JSON + Brief| G[(gold.ai_daily_briefings)]
    D & G --> H[Streamlit Executive Dashboard :8501]
