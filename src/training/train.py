"""Comparer les pipelines en validation groupée, puis évaluer le modèle retenu."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import warnings
from zipfile import BadZipFile, ZipFile

import joblib
import numpy as np
import pandas as pd
from sklearn import __version__ as sklearn_version
from sklearn.decomposition import PCA
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold, cross_validate
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from threadpoolctl import threadpool_limits

from ..features.prepare_gold import CLASSES, DEFAULT_GOLD, SEED
from ..ingestion.inspect_slopp import DEFAULT_ARCHIVE, read_spectrum
from ..ingestion.manifest import DEFAULT_MANIFEST
from ..preprocessing.spectral import common_grid
from .model import PLSDA, RamanModel, feature_columns


MODEL_NAME = "raman_classifier.joblib"
REPORT_NAME = "training_report.json"
LABELS = sorted(target for target, _ in CLASSES.values())


def validation_folds(training: pd.DataFrame):
    """Trouver des plis groupés où les quatre classes sont présentes."""
    for count in (4, 3):
        for seed in range(SEED, SEED + 64):
            splitter = StratifiedGroupKFold(n_splits=count, shuffle=True, random_state=seed)
            folds = list(splitter.split(training, training["target"], training["source_group"]))
            if all(
                training["target"].iloc[indices].nunique() == len(LABELS)
                for fold in folds for indices in fold
            ):
                return folds, seed
    raise ValueError("Impossible de créer des plis groupés couvrant les quatre classes.")


def build_pipeline(name: str, representation: str, parameters: dict) -> Pipeline:
    projection = (
        PCA(n_components=10, svd_solver="randomized", random_state=SEED)
        if representation == "pca" else "passthrough"
    )
    scale = "passthrough"
    if name == "SVM":
        scale = StandardScaler()
        classifier = SVC(kernel="rbf", class_weight="balanced", **parameters)
    elif name == "Random Forest":
        classifier = RandomForestClassifier(
            n_estimators=150, random_state=SEED, class_weight="balanced_subsample", **parameters,
        )
    elif name == "PLS-DA":
        classifier = PLSDA(**parameters)
    elif name == "Baseline":
        classifier = DummyClassifier(strategy="most_frequent")
    else:
        raise ValueError(f"Modèle inconnu : {name}")
    return Pipeline([("projection", projection), ("scale", scale), ("classifier", classifier)])


def compare_models(training: pd.DataFrame, columns: dict, folds: list) -> list[dict]:
    search = {
        "SVM": [{"C": 1}, {"C": 10}],
        "Random Forest": [{"max_features": "sqrt"}, {"max_features": 0.25}],
        "PLS-DA": [{"n_components": 2}, {"n_components": 5}],
    }
    candidates = [("Baseline", "intensities", {})] + [
        (name, representation, parameters)
        for name, settings in search.items()
        for representation in columns
        for parameters in settings
    ]
    results = []
    for name, representation, parameters in candidates:
        matrix = training[columns[representation]].to_numpy(dtype=float)
        with warnings.catch_warnings(record=True) as notices:
            warnings.simplefilter("always", ConvergenceWarning)
            scores = cross_validate(
                build_pipeline(name, representation, parameters),
                matrix,
                training["target"],
                cv=folds,
                scoring={"f1_macro": "f1_macro", "accuracy": "accuracy"},
                error_score="raise",
            )
        convergence_warnings = 0
        for notice in notices:
            if issubclass(notice.category, ConvergenceWarning):
                convergence_warnings += 1
            else:
                warnings.showwarning(notice.message, notice.category, notice.filename, notice.lineno)
        results.append({
            "model": name,
            "representation": representation,
            "parameters": parameters,
            "f1_macro_mean": float(scores["test_f1_macro"].mean()),
            "f1_macro_std": float(scores["test_f1_macro"].std()),
            "accuracy_mean": float(scores["test_accuracy"].mean()),
            "convergence_warnings": convergence_warnings,
        })
    return sorted(
        results,
        key=lambda row: (
            row["convergence_warnings"] > 0, -row["f1_macro_mean"], row["f1_macro_std"],
        ),
    )


def load_holdout_spectra(ids: pd.Series, archive_path: Path, manifest_path: Path) -> list:
    manifest = {}
    with manifest_path.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                record = json.loads(line)
                manifest[record["id"]] = record
    spectra = []
    with ZipFile(archive_path) as archive:
        for identifier in ids:
            record = manifest[identifier]
            raw = archive.read(record["path"])
            if record["archive"] != archive_path.name or sha256(raw).hexdigest() != record["sha256"]:
                raise ValueError(f"Le spectre {identifier} ne correspond pas au manifeste.")
            spectra.append(read_spectrum(raw))
    return spectra


def run(gold_path: Path, manifest_path: Path, archive_path: Path) -> tuple[RamanModel, dict]:
    gold_bytes = gold_path.read_bytes()
    data = pd.read_csv(BytesIO(gold_bytes), dtype={"id": "string"})
    if data[["id", "target", "partition", "source_group"]].isna().any().any() or not data["id"].is_unique:
        raise ValueError("Le jeu Gold contient des identifiants ou des métadonnées invalides.")
    if set(data["partition"]) != {"train", "test"}:
        raise ValueError("Le jeu Gold doit définir les partitions train et test.")
    training = data.loc[data["partition"].eq("train")].reset_index(drop=True)
    holdout = data.loc[data["partition"].eq("test")]
    if set(training["source_group"]) & set(holdout["source_group"]):
        raise ValueError("Une provenance apparaît dans les deux partitions.")
    if set(training["target"]) != set(LABELS) or set(holdout["target"]) != set(LABELS):
        raise ValueError("Chaque partition doit contenir les quatre classes attendues.")

    grid = common_grid()
    columns = feature_columns(grid)
    folds, fold_seed = validation_folds(training)
    with threadpool_limits(limits=1):
        comparisons = compare_models(training, columns, folds)
        selected = comparisons[0]
        representation = selected["representation"]
        feature_names = columns[representation]
        estimator = build_pipeline(selected["model"], representation, selected["parameters"])
        estimator.fit(training[feature_names].to_numpy(dtype=float), training["target"])
        model = RamanModel(estimator, representation, grid)

        spectra = load_holdout_spectra(holdout["id"], archive_path, manifest_path)
        features = model.transform_spectra(spectra)
        if not np.allclose(features, holdout[feature_names].to_numpy(dtype=float), atol=1e-10, rtol=1e-9):
            raise ValueError("Les caractéristiques recalculées diffèrent du jeu Gold.")
        predicted = estimator.predict(features)

    target = holdout["target"]
    report = {
        "gold_sha256": sha256(gold_bytes).hexdigest(),
        "scikit_learn": sklearn_version,
        "seed": SEED,
        "fold_seed": fold_seed,
        "training_count": len(training),
        "holdout_count": len(holdout),
        "validation_folds": [
            training.iloc[validation]["target"].value_counts().to_dict()
            for _, validation in folds
        ],
        "comparisons": comparisons,
        "selected": selected,
        "holdout": {
            "labels": LABELS,
            "confusion_matrix": confusion_matrix(target, predicted, labels=LABELS).tolist(),
            "metrics": classification_report(target, predicted, labels=LABELS, output_dict=True, zero_division=0),
            "predictions": [
                {"id": identifier, "actual": actual, "predicted": prediction}
                for identifier, actual, prediction in zip(holdout["id"], target, predicted)
            ],
        },
    }
    return model, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=Path("models"))
    parser.add_argument("--track", action="store_true", help="enregistrer le résultat dans MLflow")
    args = parser.parse_args()
    try:
        model, report = run(args.gold, args.manifest, args.archive)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output_dir) as temporary:
            model_path = Path(temporary) / MODEL_NAME
            report_path = Path(temporary) / REPORT_NAME
            joblib.dump(model, model_path, compress=3)
            report["model_sha256"] = sha256(model_path.read_bytes()).hexdigest()
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            model_path.replace(args.output_dir / MODEL_NAME)
            report_path.replace(args.output_dir / REPORT_NAME)
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Échec de l’entraînement : {error}\n")

    selected = report["selected"]
    holdout = report["holdout"]["metrics"]
    print(f"Configuration retenue : {selected['model']} / {selected['representation']}")
    print(f"F1 macro validation : {selected['f1_macro_mean']:.3f}")
    print(f"Test : accuracy {holdout['accuracy']:.3f}, F1 macro {holdout['macro avg']['f1-score']:.3f}")
    print(f"Modèle et rapport enregistrés dans {args.output_dir}.")
    if args.track:
        from .track_mlflow import REGISTERED_MODEL, default_tracking_uri, track

        run_id, candidate = track(
            default_tracking_uri(), args.output_dir / REPORT_NAME, args.output_dir / MODEL_NAME,
        )
        print(f"Run MLflow : {run_id} · candidat {REGISTERED_MODEL} version {candidate}")


if __name__ == "__main__":
    main()
