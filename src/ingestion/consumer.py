"""Lire Kafka et enregistrer les spectres originaux dans le bucket MinIO."""

import argparse
from base64 import b64decode
from hashlib import sha256
import json
from os import getenv
import re
from time import monotonic

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from confluent_kafka import Consumer, KafkaException
from dotenv import load_dotenv

from .settings import TOPIC, kafka_address


def storage_client():
    port = getenv("MINIO_API_HOST_PORT", "9000")
    return boto3.client(
        "s3",
        endpoint_url=getenv("MINIO_ENDPOINT_URL", f"http://127.0.0.1:{port}"),
        aws_access_key_id=getenv("MINIO_ROOT_USER", "microplastic"),
        aws_secret_access_key=getenv("MINIO_ROOT_PASSWORD", "microplastic-minio-dev"),
        region_name="us-east-1",
        config=Config(s3={"addressing_style": "path"}, connect_timeout=5, read_timeout=10),
    )


def store_spectrum(storage, bucket: str, message) -> tuple[str, bool]:
    event = json.loads(message.value())
    record = event["metadata"]
    identifier = record["id"]
    if not re.fullmatch(r"[a-f0-9]{64}", identifier) or message.key() != identifier.encode("ascii"):
        raise ValueError("La clé Kafka ne correspond pas à l'identifiant du spectre.")
    raw = b64decode(event["content_base64"], validate=True)
    if sha256(raw).hexdigest() != record["sha256"]:
        raise ValueError(f"Empreinte du fichier incorrecte pour {identifier}.")

    key = f"{identifier}.txt"
    metadata = {
        "spectrum": json.dumps(record, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    }
    try:
        storage.put_object(
            Bucket=bucket, Key=key, Body=raw, ContentType="text/plain",
            Metadata=metadata, IfNoneMatch="*",
        )
    except ClientError as error:
        if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
            raise
        existing = storage.head_object(Bucket=bucket, Key=key)
        if existing["Metadata"] != metadata or existing["ContentLength"] != len(raw):
            raise ValueError(f"Le spectre {identifier} existe avec un contenu ou des métadonnées différents.") from error
        return key, False
    return key, True


def consume(args: argparse.Namespace) -> None:
    storage = storage_client()
    consumer = Consumer({
        "bootstrap.servers": kafka_address(),
        "group.id": args.group,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    })
    processed = 0
    last_message = monotonic()
    try:
        consumer.subscribe([args.topic])
        while args.limit is None or processed < args.limit:
            message = consumer.poll(1)
            if message is None:
                if args.idle_timeout is not None and monotonic() - last_message >= args.idle_timeout:
                    raise TimeoutError(f"Aucun nouveau message après {args.idle_timeout} secondes.")
                continue
            if message.error():
                raise KafkaException(message.error())

            key, created = store_spectrum(storage, args.bucket, message)
            offsets = consumer.commit(message=message, asynchronous=False)
            for offset in offsets:
                if offset.error is not None:
                    raise KafkaException(offset.error)
            status = "stocké" if created else "déjà présent"
            print(f"{status} : {args.bucket}/{key}", flush=True)
            processed += 1
            last_message = monotonic()
    finally:
        consumer.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", default=TOPIC)
    parser.add_argument("--bucket", default="spectra-raw")
    parser.add_argument("--group", default="microplastic-ingestion")
    parser.add_argument("--limit", type=int, help="nombre maximal de messages à traiter")
    parser.add_argument("--idle-timeout", type=int, help="temps maximal sans message, en secondes")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit doit être supérieur à zéro")
    if args.idle_timeout is not None and args.idle_timeout < 1:
        parser.error("--idle-timeout doit être supérieur à zéro")

    load_dotenv(".env")
    try:
        consume(args)
    except KeyboardInterrupt:
        print("Consommateur arrêté.")
    except (BotoCoreError, ClientError, KafkaException, KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"Échec de la consommation : {error}\n")


if __name__ == "__main__":
    main()
