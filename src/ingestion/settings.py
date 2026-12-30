"""Configuration de l'ingestion depuis Windows et le fichier .env local."""

from os import getenv


TOPIC = "raman-spectra"


def kafka_address() -> str:
    port = getenv("KAFKA_HOST_PORT", "9092")
    return getenv("KAFKA_BOOTSTRAP_SERVERS", f"127.0.0.1:{port}")
