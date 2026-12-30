"""Vérifier que le manifeste correspond aux fichiers et à l’inventaire du ZIP."""

import argparse
import json
from pathlib import Path
from zipfile import BadZipFile

from .inspect_slopp import DEFAULT_ARCHIVE
from .manifest import DEFAULT_MANIFEST, build_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    try:
        with args.manifest.open(encoding="utf-8") as lines:
            recorded = [json.loads(line) for line in lines if line.strip()]
        expected = build_manifest(args.archive)
        if recorded != expected:
            raise ValueError("Le manifeste diffère de l’archive. Régénérer le manifeste avant l’entraînement.")
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Échec de la validation : {error}\n")
    print(f"{len(expected)} spectres vérifiés dans {args.manifest}.")


if __name__ == "__main__":
    main()
