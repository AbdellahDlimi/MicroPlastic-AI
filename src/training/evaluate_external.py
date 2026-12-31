"""Évaluer le classifieur RaMPI gelé sur une sélection vérifiée de SLoPP."""

import argparse
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
from zipfile import ZipFile

import joblib
import numpy as np

from ..ingestion.inspect_slopp import DEFAULT_ARCHIVE, read_spectrum
from ..ingestion.manifest import build_manifest
from .train_rampi import DEFAULT_OUTPUT, evaluation, representation


POLYMERS = {
    "pe": "polyethylene", "polyethylene": "polyethylene",
    "pp": "polypropylene", "polypropylene": "polypropylene",
    "ps": "polystyrene", "polystyrene": "polystyrene",
    "pet": "polyethylene terephthalate", "polyethylene terephthalate": "polyethylene terephthalate",
}


def sha256(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def evaluate(archive_path: Path, model_path: Path, output: Path):
    records = build_manifest(archive_path)
    bundle = joblib.load(model_path)
    model = bundle["identification"]
    grid = bundle["grille"]
    derivative = bundle["configuration_identification"]["dérivée"]
    supported = set(model.classes_)
    entries, raw = [], []
    exclusions = Counter()
    with ZipFile(archive_path) as archive:
        for record in records:
            if record["inventory_status"] != "matched":
                exclusions["inventaire_non_rapproché"] += 1
                continue
            inventory = record["inventory_matches"][0]
            label = POLYMERS.get(str(inventory["polymer"]).strip().lower())
            folder_label = POLYMERS.get(record["label"].strip().lower())
            if label is None or label not in supported or folder_label != label:
                exclusions["hors_des_quatre_classes_ou_libellé_ambigu"] += 1
                continue
            axis, intensity = read_spectrum(archive.read(record["path"]))
            if axis[0] > grid[0] or axis[-1] < grid[-1]:
                exclusions["plage_spectrale_insuffisante"] += 1
                continue
            entries.append({
                "id": inventory["id"], "library": record["library"], "reference": label,
            })
            raw.append(np.interp(grid, axis, intensity))
    if not entries:
        raise ValueError("Aucun spectre compatible avec le classifieur RaMPI.")

    raw = np.vstack(raw)
    processed = representation(raw, derivative)
    predicted = model.predict(processed)
    reference = np.asarray([entry["reference"] for entry in entries])
    labels = sorted(set(reference) | set(predicted))
    subsets = {}
    for scope in ("Ensemble", "SLoPP", "SLoPP-E"):
        mask = np.asarray([scope == "Ensemble" or entry["library"] == scope for entry in entries])
        if mask.any():
            subsets[scope] = {"total": int(mask.sum()), **evaluation(reference[mask], predicted[mask], labels)}
    for entry, prediction in zip(entries, predicted):
        entry["prediction"] = prediction

    report = {
        "model": "PLS-DA RaMPI",
        "modelSha256": sha256(model_path),
        "archiveSha256": sha256(archive_path),
        "source": "https://doi.org/10.1021/acs.analchem.9b03626",
        "totalArchive": len(records),
        "exclusions": dict(exclusions),
        "axis": grid.tolist(),
        "derivative": derivative,
        "entries": entries,
        "subsets": subsets,
    }
    output.mkdir(parents=True, exist_ok=True)
    np.stack((raw, processed), axis=1).astype("<f4").tofile(output / "spectres.bin")
    (output / "rapport.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(entries)}/{len(records)} spectres évalués par PLS-DA RaMPI.")
    print(json.dumps(subsets["Ensemble"]["scores"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--model", type=Path, default=DEFAULT_OUTPUT / "plsda.joblib")
    parser.add_argument("--output", type=Path, default=Path("frontend/public/external"))
    args = parser.parse_args()
    evaluate(args.archive, args.model, args.output)


if __name__ == "__main__":
    main()
