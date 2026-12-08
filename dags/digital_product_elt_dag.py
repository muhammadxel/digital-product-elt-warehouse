from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator
import sys

sys.path.insert(0, "/opt/airflow/scripts")

from extract_load_bronze import run_bronze_ingestion
from transform_and_validate import run_transformations, run_data_quality_checks
from generate_ai_briefing import run_ai_briefing

default_args = {
    "owner": "idris_data_eng",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
}

with DAG(
    dag_id="digital_product_marketing_elt_pipeline",
    default_args=default_args,
    description="End-to-End ELT Warehouse (Bronze -> Silver -> Gold) + Data Quality + Gemini AI Growth Briefings",
    schedule_interval="@daily",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    tags=["elt", "medallion", "marketing", "gemini-ai"],
) as dag:

    extract_load_task = PythonOperator(
        task_id="extract_load_bronze",
        python_callable=run_bronze_ingestion,
        op_kwargs={"execution_date_str": "{{ ds }}"},
    )

    transform_task = PythonOperator(
        task_id="transform_silver_gold",
        python_callable=run_transformations,
    )

    dq_gate_task = PythonOperator(
        task_id="validate_data_quality",
        python_callable=run_data_quality_checks,
    )

    ai_briefing_task = PythonOperator(
        task_id="generate_ai_briefing",
        python_callable=run_ai_briefing,
        op_kwargs={"target_date_str": "{{ ds }}"},
    )

    extract_load_task >> transform_task >> dq_gate_task >> ai_briefing_task