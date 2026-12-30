"""Préparer les caractéristiques et un découpage provisoire par provenance."""

import argparse
import json
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from ..ingestion.inspect_slopp import DEFAULT_ARCHIVE, read_archive_inventory, spectrum_id
from ..ingestion.manifest import DEFAULT_MANIFEST
from ..preprocessing.prepare_dataset import DEFAULT_OUTPUT as DEFAULT_SILVER, METADATA_COLUMNS
from ..preprocessing.spectral import common_grid
from .extraction import PEAK_COLUMNS, extract_features


DEFAULT_GOLD = Path("data/gold/spectra_features.csv")
CLASSES = {
    "Polyethylene": ("PE", {"pe", "polyethylene", "oxidized pe"}),
    "Polypropylene": ("PP", {"pp", "polypropylene"}),
    "Polystyrene": ("PS", {"ps", "polystyrene"}),
    "Polyethylene Terephthalate": ("PET", {"pet", "polyethylene terephthalate"}),
}
SEED = 42
TEST_FRACTION = 0.2


def normalized_text(value: object) -> str:
    return " ".join(str(value or "").casefold().split())


def grouped_holdout(targets: pd.Series, groups: pd.Series) -> np.ndarray:
    _, encoded = np.unique(targets, return_inverse=True)
    totals = np.bincount(encoded)
    splitter = GroupShuffleSplit(n_splits=256, test_size=TEST_FRACTION, random_state=SEED)
    best_test = None
    best_score = None
    for train, test in splitter.split(encoded, groups=groups):
        test_counts = np.bincount(encoded[test], minlength=len(totals))
        # Deux exemples au minimum par classe dans chacune des partitions.
        if (test_counts < 2).any() or (totals - test_counts < 2).any():
            continue
        score = (
            float(np.abs(test_counts / totals - TEST_FRACTION).sum()),
            abs(len(test) / len(targets) - TEST_FRACTION),
        )
        if best_score is None or score < best_score:
            best_score = score
            best_test = test
    if best_test is None:
        raise ValueError("Aucun découpage par provenance ne couvre les quatre classes.")
    partition = np.full(len(targets), "train", dtype="<U5")
    partition[best_test] = "test"
    return partition


def build_gold(silver_path: Path, manifest_path: Path, archive_path: Path) -> tuple[pd.DataFrame, int]:
    grid = common_grid()
    intensity_columns = [f"raman_{shift:g}_cm_1" for shift in grid]
    silver = pd.read_csv(silver_path, dtype={"id": "string"})
    if silver.columns.tolist() != [*METADATA_COLUMNS, *intensity_columns]:
        raise ValueError("Le CSV Silver ne correspond pas à la grille Raman attendue.")
    if silver["id"].isna().any() or not silver["id"].is_unique:
        raise ValueError("Les identifiants du CSV Silver doivent être présents et uniques.")
    silver = silver.set_index("id")

    with manifest_path.open(encoding="utf-8") as lines:
        manifest = pd.DataFrame(json.loads(line) for line in lines if line.strip())
    manifest = manifest.set_index("id", verify_integrity=True)
    if set(manifest.index) != set(silver.index):
        raise ValueError("Les identifiants du CSV Silver et du manifeste diffèrent.")
    with ZipFile(archive_path) as archive:
        inventory = read_archive_inventory(archive, include_source=True)

    selected = []
    excluded = 0
    candidates = manifest.loc[manifest["label"].isin(CLASSES)].sort_index()
    for record in candidates.itertuples():
        identifier = record.Index
        current = silver.loc[identifier]
        if (current["library"], current["label"], current["inventory_status"]) != (
            record.library, record.label, record.inventory_status,
        ) or record.archive != archive_path.name:
            raise ValueError(f"Les métadonnées de {identifier} diffèrent du manifeste ou de l’archive.")
        if record.inventory_status != "matched":
            excluded += 1
            continue

        key = record.library, spectrum_id(PurePosixPath(record.path).stem)
        target, aliases = CLASSES[record.label]
        matches = inventory.get(key, [])
        if len(matches) != 1 or normalized_text(matches[0]["polymer"]) not in aliases:
            raise ValueError(f"Libellé Excel à vérifier avant de sélectionner {record.path}.")
        source = matches[0]["source"]
        if not normalized_text(source):
            raise ValueError(f"Provenance Excel manquante pour {record.path}.")
        selected.append({
            "id": identifier,
            "library": record.library,
            "label": record.label,
            "target": target,
            "inventory_polymer": str(matches[0]["polymer"]).strip(),
            "source": str(source).strip(),
            "source_group": normalized_text(source),
        })

    metadata = pd.DataFrame(selected)
    expected_targets = {target for target, _ in CLASSES.values()}
    if metadata.empty or set(metadata["target"]) != expected_targets:
        raise ValueError("Les quatre classes attendues doivent être représentées.")
    metadata["partition"] = grouped_holdout(metadata["target"], metadata["source_group"])
    intensities = silver.loc[metadata["id"], intensity_columns].to_numpy(dtype=float)
    first, second, peaks = extract_features(intensities, grid)
    data = pd.DataFrame(
        np.column_stack((intensities, first, second, peaks)),
        columns=[
            *intensity_columns,
            *(f"d1_{shift:g}_cm_1" for shift in grid),
            *(f"d2_{shift:g}_cm_1" for shift in grid),
            *PEAK_COLUMNS,
        ],
    )
    return pd.concat([metadata, data], axis=1), excluded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--silver", type=Path, default=DEFAULT_SILVER)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output", type=Path, default=DEFAULT_GOLD)
    args = parser.parse_args()
    try:
        if args.output.resolve() in {path.resolve() for path in (args.silver, args.manifest, args.archive)}:
            raise ValueError("Le fichier Gold doit avoir un chemin différent des entrées.")
        data, excluded = build_gold(args.silver, args.manifest, args.archive)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=args.output.parent, delete=False,
        )
        try:
            with temporary:
                data.to_csv(temporary, index=False)
            Path(temporary.name).replace(args.output)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Échec de la préparation Gold : {error}\n")
    print(pd.crosstab(data["target"], data["partition"]).to_string())
    print(f"{len(data)} spectres retenus, {excluded} candidats écartés.")
    print(f"CSV écrit dans {args.output}")


if __name__ == "__main__":
    main()
