"""Publier les fichiers Raman et leurs métadonnées dans Kafka."""

import argparse
from base64 import b64encode
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from confluent_kafka import KafkaException, Producer
from dotenv import load_dotenv

from .inspect_slopp import DEFAULT_ARCHIVE
from .manifest import DEFAULT_MANIFEST
from .settings import TOPIC, kafka_address


def publish(archive_path: Path, manifest_path: Path, topic: str, limit: int | None) -> int:
    producer = Producer({
        "bootstrap.servers": kafka_address(),
        "enable.idempotence": True,
        "message.timeout.ms": 20_000,
    })
    delivery_errors = []

    def on_delivery(error, message):
        if error is not None:
            delivery_errors.append(str(error))

    sent = 0
    with ZipFile(archive_path) as archive, manifest_path.open(encoding="utf-8") as manifest:
        lines = (line for line in manifest if line.strip())
        for line in islice(lines, limit):
            record = json.loads(line)
            if record["archive"] != archive_path.name:
                raise ValueError(f"{record['path']} provient d'une autre archive")
            raw = archive.read(record["path"])
            if sha256(raw).hexdigest() != record["sha256"]:
                raise ValueError(f"{record['path']} ne correspond pas au manifeste")

            event = {"metadata": record, "content_base64": b64encode(raw).decode("ascii")}
            producer.produce(
                topic,
                key=record["id"],
                value=json.dumps(event).encode("utf-8"),
                on_delivery=on_delivery,
            )
            producer.poll(0)
            sent += 1

    pending = producer.flush(30)
    if pending or delivery_errors:
        detail = delivery_errors[0] if delivery_errors else "confirmation Kafka expirée"
        raise RuntimeError(f"{len(delivery_errors)} en erreur, {pending} en attente : {detail}")
    if sent == 0:
        raise ValueError("Le manifeste ne contient aucun spectre.")
    return sent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--topic", default=TOPIC)
    parser.add_argument("--limit", type=int, help="nombre maximal de spectres à publier")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit doit être supérieur à zéro")

    load_dotenv(".env")
    try:
        sent = publish(args.archive, args.manifest, args.topic, args.limit)
    except (BadZipFile, BufferError, KafkaException, KeyError, OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Échec de la publication : {error}\n")
    print(f"{sent} message(s) confirmé(s) par Kafka dans {args.topic}.")


if __name__ == "__main__":
    main()
