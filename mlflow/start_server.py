"""Démarrer le serveur local avec PostgreSQL et les artefacts MinIO."""

import os
from urllib.parse import quote

from dotenv import load_dotenv
from mlflow.cli import cli


def main() -> None:
    load_dotenv(".env")
    settings = os.environ
    postgres_user = quote(settings.get("POSTGRES_USER", "microplastic"), safe="")
    postgres_password = quote(settings.get("POSTGRES_PASSWORD", "microplastic-postgres-dev"), safe="")
    postgres_host = settings.get("MLFLOW_POSTGRES_HOST", "127.0.0.1")
    postgres_port = settings.get("MLFLOW_POSTGRES_PORT", settings.get("POSTGRES_HOST_PORT", "5433"))
    database_uri = f"postgresql+psycopg2://{postgres_user}:{postgres_password}@{postgres_host}:{postgres_port}/mlflow"

    minio_port = settings.get("MINIO_API_HOST_PORT", "9000")
    settings.setdefault("MLFLOW_S3_ENDPOINT_URL", f"http://127.0.0.1:{minio_port}")
    settings["AWS_ACCESS_KEY_ID"] = settings.get("MINIO_ROOT_USER", "microplastic")
    settings["AWS_SECRET_ACCESS_KEY"] = settings.get("MINIO_ROOT_PASSWORD", "microplastic-minio-dev")
    settings.pop("AWS_SESSION_TOKEN", None)
    settings.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    settings["MLFLOW_BACKEND_STORE_URI"] = database_uri

    host = settings.get("MLFLOW_BIND_HOST", "127.0.0.1")
    port = settings.get("MLFLOW_PORT", settings.get("MLFLOW_HOST_PORT", "5000"))
    cli([
        "server", "--host", host, "--port", port, "--workers", "1",
        "--serve-artifacts", "--artifacts-destination", "s3://mlflow-artifacts",
        "--allowed-hosts", "127.0.0.1:*,localhost:*,mlflow:*,host.docker.internal:*",
    ])


if __name__ == "__main__":
    main()
