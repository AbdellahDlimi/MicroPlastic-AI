SELECT format('CREATE DATABASE %I', required.name)
FROM (VALUES ('airflow'), ('mlflow')) AS required(name)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_database WHERE datname = required.name
)
\gexec
