"""Construire le manifeste des spectres Raman à partir du ZIP de référence."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from .inspect_slopp import (
    DEFAULT_ARCHIVE,
    LIBRARIES,
    read_archive_inventory,
    read_spectrum,
    spectrum_id,
)


DEFAULT_MANIFEST = Path("data/metadata/manifest.jsonl")


def build_manifest(path: Path) -> list[dict]:
    records = []
    identifiers = set()
    with ZipFile(path) as archive:
        inventory = read_archive_inventory(archive)
        for item in sorted(archive.infolist(), key=lambda item: item.filename):
            entry = PurePosixPath(item.filename)
            if item.is_dir() or entry.suffix.lower() != ".txt":
                continue
            if len(entry.parts) != 4 or entry.parts[1] not in LIBRARIES:
                raise ValueError(f"Chemin de spectre inattendu : {item.filename}")

            library, label = entry.parts[1:3]
            library_id = spectrum_id(entry.stem)
            identifier = sha256(f"{library}/{library_id}".encode("utf-8")).hexdigest()
            if identifier in identifiers:
                raise ValueError(f"Identifiant spectral répété : {item.filename}")
            identifiers.add(identifier)

            raw = archive.read(item)
            try:
                shifts, intensities = read_spectrum(raw)
                if min(intensities) == max(intensities):
                    raise ValueError("intensité constante")
            except ValueError as error:
                raise ValueError(f"{item.filename} : {error}") from error

            matches = inventory.get((library, library_id), [])
            records.append({
                "id": identifier,
                "library": library,
                "label": label,
                "archive": path.name,
                "path": item.filename,
                "inventory_status": "matched" if len(matches) == 1 else (
                    "ambiguous" if matches else "missing"
                ),
                "inventory_matches": matches,
                "sha256": sha256(raw).hexdigest(),
                "points": len(shifts),
                "shift_min_cm_1": shifts[0],
                "shift_max_cm_1": shifts[-1],
            })
    if not records:
        raise ValueError("Aucun spectre TXT trouvé dans l'archive.")
    return records


def write_manifest(records: list[dict], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False
    )
    temporary_path = Path(temporary.name)
    try:
        with temporary as output:
            for record in records:
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    if args.archive.resolve() == args.output.resolve():
        parser.error("le fichier de sortie doit être différent de l'archive")
    try:
        records = build_manifest(args.archive)
        write_manifest(records, args.output)
    except (OSError, BadZipFile, ValueError) as error:
        parser.exit(1, f"Échec du manifeste : {error}\n")

    counts = Counter(record["inventory_status"] for record in records)
    print(
        f"{len(records)} spectres dans {args.output} "
        f"({counts['matched']} rapprochés, {counts['missing']} sans correspondance, "
        f"{counts['ambiguous']} ambigus)."
    )


if __name__ == "__main__":
    main()
