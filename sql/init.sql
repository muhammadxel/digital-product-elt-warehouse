-- Create separate database for Apache Airflow internal metadata
CREATE DATABASE airflow;

-- Connect to the warehouse database and initialize Medallion schemas
\c warehouse;

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- Audit log table to track every pipeline run & row count
CREATE TABLE IF NOT EXISTS bronze.pipeline_audit_log (
    run_id VARCHAR(100) PRIMARY KEY,
    execution_date DATE NOT NULL,
    source_table VARCHAR(100) NOT NULL,
    rows_loaded INT NOT NULL,
    status VARCHAR(30) NOT NULL,
    loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);