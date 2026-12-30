"""Orchestration manuelle de la chaîne d’entraînement Raman."""

from datetime import datetime, timedelta, timezone

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG


PYTHON = "/opt/airflow/venvs/pipeline/bin/python"

with DAG(
    dag_id="microplastic_training",
    description="Du manifeste Raman au modèle candidat dans MLflow",
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(seconds=45)},
    tags=["microplastic", "raman", "mlops"],
) as dag:
    tasks = [
        BashOperator(
            task_id=task_id,
            bash_command=f"{PYTHON} -B -m {module}",
            cwd="/workspace",
            do_xcom_push=False,
            execution_timeout=timedelta(minutes=10),
        )
        for task_id, module in (
            ("validate_manifest", "src.ingestion.validate_manifest"),
            ("prepare_silver", "src.preprocessing.prepare_dataset"),
            ("prepare_gold", "src.features.prepare_gold"),
            ("train_and_evaluate", "src.training.train"),
            ("track_candidate", "src.training.track_mlflow"),
        )
    ]
    for upstream, downstream in zip(tasks, tasks[1:]):
        upstream >> downstream
