"""Exporter une ligne par spectre prétraité avec ses métadonnées."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from ..ingestion.inspect_slopp import DEFAULT_ARCHIVE, read_spectrum
from ..ingestion.manifest import DEFAULT_MANIFEST
from .spectral import Normalization, common_grid, preprocess_spectrum


DEFAULT_OUTPUT = Path("data/processed/spectra_preprocessed.csv")
METADATA_COLUMNS = ("id", "library", "label", "inventory_status")


def export_dataset(
    archive_path: Path, manifest_path: Path, output_path: Path, normalization: Normalization,
) -> tuple[int, int]:
    if output_path.resolve() in {archive_path.resolve(), manifest_path.resolve()}:
        raise ValueError("Le CSV doit avoir un chemin différent du manifeste et de l’archive.")

    grid = common_grid()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=output_path.parent, delete=False,
    )
    temporary_path = Path(temporary.name)
    identifiers = set()
    try:
        with (
            temporary as output,
            ZipFile(archive_path) as archive,
            manifest_path.open(encoding="utf-8") as manifest,
        ):
            writer = csv.writer(output)
            writer.writerow([*METADATA_COLUMNS, *(f"raman_{shift:g}_cm_1" for shift in grid)])
            for line in manifest:
                if not line.strip():
                    continue
                record = json.loads(line)
                path = record["path"]
                try:
                    if record["id"] in identifiers:
                        raise ValueError("identifiant répété dans le manifeste")
                    if record["archive"] != archive_path.name:
                        raise ValueError("le spectre provient d’une autre archive")
                    raw = archive.read(path)
                    if sha256(raw).hexdigest() != record["sha256"]:
                        raise ValueError("l’empreinte du TXT diffère du manifeste")
                    axis, intensity = read_spectrum(raw)
                    stages = preprocess_spectrum(axis, intensity, grid, normalization=normalization)
                    metadata = [record[column] for column in METADATA_COLUMNS]
                    writer.writerow([*metadata, *stages.normalized])
                except (KeyError, ValueError) as error:
                    raise ValueError(f"{path} : {error}") from error
                identifiers.add(record["id"])
        if not identifiers:
            raise ValueError("Le manifeste ne contient aucun spectre.")
        temporary_path.replace(output_path)
    finally:
        temporary_path.unlink(missing_ok=True)

    return len(identifiers), grid.size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--normalization", choices=("vector", "snv"), default="vector")
    args = parser.parse_args()
    try:
        rows, points = export_dataset(args.archive, args.manifest, args.output, args.normalization)
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Échec du prétraitement : {error}\n")
    print(f"{rows} spectres × {points} intensités, plus {len(METADATA_COLUMNS)} colonnes de métadonnées.")
    print(f"CSV écrit dans {args.output}")


if __name__ == "__main__":
    main()
