"""Initialisation et lecture de l’historique applicatif PostgreSQL."""

from contextlib import contextmanager
from os import getenv

import psycopg2
from psycopg2.extras import RealDictCursor


@contextmanager
def cursor():
    connection = psycopg2.connect(
        host=getenv("API_POSTGRES_HOST", "127.0.0.1"),
        port=getenv("API_POSTGRES_PORT", getenv("POSTGRES_HOST_PORT", "5433")),
        dbname=getenv("POSTGRES_DB", "microplastic"),
        user=getenv("POSTGRES_USER", "microplastic"),
        password=getenv("POSTGRES_PASSWORD", "microplastic-postgres-dev"),
        connect_timeout=5,
    )
    try:
        with connection, connection.cursor(cursor_factory=RealDictCursor) as current:
            yield current
    finally:
        connection.close()


def init_history() -> None:
    with cursor() as current:
        current.execute("""
            CREATE TABLE IF NOT EXISTS predictions (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                filename TEXT NOT NULL,
                material TEXT NOT NULL,
                model_name TEXT NOT NULL,
                model_version INTEGER NOT NULL CHECK (model_version > 0),
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def database_ready() -> None:
    with cursor() as current:
        current.execute("SELECT 1")


def store_prediction(filename: str, material: str, model_name: str, model_version: int) -> dict:
    with cursor() as current:
        current.execute("""
            INSERT INTO predictions (filename, material, model_name, model_version)
            VALUES (%s, %s, %s, %s)
            RETURNING id, filename, material, model_name, model_version, created_at
        """, (filename, material, model_name, model_version))
        return dict(current.fetchone())


def recent_predictions(limit: int, before_id: int | None) -> list[dict]:
    with cursor() as current:
        if before_id is None:
            current.execute("""
                SELECT id, filename, material, model_name, model_version, created_at
                FROM predictions ORDER BY id DESC LIMIT %s
            """, (limit,))
        else:
            current.execute("""
                SELECT id, filename, material, model_name, model_version, created_at
                FROM predictions WHERE id < %s ORDER BY id DESC LIMIT %s
            """, (before_id, limit))
        return [dict(row) for row in current.fetchall()]
