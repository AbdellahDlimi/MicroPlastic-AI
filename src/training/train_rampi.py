"""Auditer RaMPI et évaluer la détection et l'identification par PLS-DA."""

import argparse
import json
from pathlib import Path
import re

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from renishawWiRE import WDFReader
from scipy.signal import savgol_filter
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import SGDClassifier
from sklearn.metrics import (
    accuracy_score, classification_report, confusion_matrix,
    f1_score, jaccard_score, matthews_corrcoef, precision_recall_fscore_support,
)
from sklearn.model_selection import StratifiedGroupKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .model import PLSDA


DEFAULT_DATA = Path("data/raw/RaMPI")
DEFAULT_OUTPUT = Path("data/processed/rampi")
GRID = np.arange(720.0, 1800.1, 2.0)
SEED = 42
BACKGROUND = "blank"
DETECTION_LABELS = ["fond", "plastique"]


def map_key(name: str) -> str:
    key = name.strip().lower().replace("-", "_").removeprefix("assig_").removeprefix("map_")
    return "env_pp_pe" if key == "env_pp_pe_1" else key


def index_maps(paths):
    indexed = {}
    for path in sorted(paths):
        key = map_key(path.stem)
        if key in indexed:
            raise ValueError(f"Deux fichiers correspondent à la carte {key}.")
        indexed[key] = path
    return indexed


def interpolate(spectra, axis, grid):
    order = np.argsort(axis)
    return np.stack([np.interp(grid, axis[order], spectrum[order]) for spectrum in spectra])


def load_dataset(directory: Path):
    maps = index_maps((directory / "maps").glob("*.wdf"))
    assignments = index_maps((directory / "assignments").glob("*.csv"))
    metadata = pd.read_csv(directory / "RaMPI-metadata.csv")
    metadata = {
        map_key(row[0]): (int(row[4]), int(row[5]))
        for row in metadata.itertuples(index=False, name=None)
    }
    if not maps or not maps.keys() == assignments.keys() == metadata.keys():
        raise ValueError("Chaque carte RaMPI doit avoir un WDF, un CSV et une entrée de métadonnées.")

    audit = []
    retained = []
    measurements = []
    for key, path in maps.items():
        table = pd.read_csv(assignments[key])
        labels = table["assignment"].str.strip().str.lower()
        if labels.isna().any() or labels.eq("").any():
            raise ValueError(f"Étiquette manquante dans {assignments[key].name}.")
        expected_total, expected_plastic = metadata[key]
        plastic = int(labels.ne(BACKGROUND).sum())
        reader = WDFReader(str(path))
        try:
            axis = np.asarray(reader.xdata)
            spectra = reader.spectra.reshape(-1, axis.size)
            csv_axis = table.columns.drop("assignment").to_numpy(dtype=float)
            csv_intensities = table.drop(columns="assignment").to_numpy()
            if (
                len(spectra) != len(table)
                or len(reader.xpos) != len(table)
                or len(reader.ypos) != len(table)
                or not np.isfinite(spectra).all()
                or not np.isfinite(csv_intensities).all()
                or not np.isfinite(reader.xpos).all()
                or not np.isfinite(reader.ypos).all()
                or axis.min() > GRID[0]
                or axis.max() < GRID[-1]
            ):
                raise ValueError(f"Spectres ou coordonnées non valides pour {path.name}.")
            # Vérifier que les lignes annotées suivent l'ordre des mesures WDF.
            on_csv_axis = interpolate(spectra, axis, csv_axis)
            denominator = np.maximum(np.linalg.norm(csv_intensities, axis=1), 1)
            relative_error = np.linalg.norm(on_csv_axis - csv_intensities, axis=1) / denominator
            close_fraction = float(np.mean(relative_error <= 0.02))
            reason = None
            if (len(table), plastic) != (expected_total, expected_plastic):
                reason = "effectifs différents des métadonnées"
            elif close_fraction < 0.95:
                reason = "ordre spectral CSV/WDF insuffisamment concordant"
            audit.append({
                "carte": path.stem,
                "annotations": assignments[key].name,
                "spectres_csv": len(table),
                "spectres_métadonnées": expected_total,
                "plastiques_csv": plastic,
                "plastiques_métadonnées": expected_plastic,
                "fraction_erreur_spectrale_au_plus_2_pct": close_fraction,
                "exclusion": reason,
            })
            if reason is not None:
                continue
            retained.append(pd.DataFrame({
                "carte": path.stem,
                "groupe": re.sub(r"_[12]$", "", key),
                "x_um": reader.xpos,
                "y_um": reader.ypos,
                "reference": labels,
            }))
            measurements.append(interpolate(spectra, axis, GRID))
        finally:
            reader.close()
    return audit, pd.concat(retained, ignore_index=True), np.vstack(measurements)


def representation(spectra, derivative):
    filtered = savgol_filter(spectra, 11, 3, deriv=derivative, delta=2.0, axis=1)
    norms = np.linalg.norm(filtered, axis=1, keepdims=True)
    return np.divide(filtered, norms, out=np.zeros_like(filtered), where=norms > 0)


def validation_folds(spectra, target, groups):
    classes = set(target)
    rare_groups = set()
    for label in classes:
        label_groups = set(groups[target == label])
        if len(label_groups) == 1:
            rare_groups.update(label_groups)
    fixed_mask = np.isin(groups, list(rare_groups))
    fixed = np.flatnonzero(fixed_mask)
    eligible = np.flatnonzero(~fixed_mask)
    for seed in range(SEED, SEED + 32):
        cv = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=seed)
        folds = [
            (np.concatenate([fixed, eligible[train]]), eligible[validation])
            for train, validation in cv.split(spectra[eligible], target[eligible], groups[eligible])
        ]
        if all(set(target[train]) == classes for train, _ in folds):
            break
    else:
        raise ValueError("Impossible de garder toutes les classes dans l'entraînement des plis groupés.")
    validation = {"plis": len(folds), "graine": seed, "groupes_toujours_en_entraînement": sorted(rare_groups)}
    return folds, validation


def fit_models(spectra, target, groups, compare):
    folds, validation = validation_folds(spectra, target, groups)
    matrices = {order: representation(spectra, order) for order in (0, 1, 2)}
    candidates = {
        "PLS-DA": [
            (PLSDA(n_components=n), {"composantes": n}) for n in (2, 5, 10)
        ],
    }
    if compare:
        candidates["SVM linéaire"] = [(
            make_pipeline(
                StandardScaler(),
                SGDClassifier(
                    loss="hinge", alpha=0.0001, max_iter=2000, tol=1e-3,
                    class_weight="balanced", random_state=SEED, n_jobs=4,
                ),
            ),
            {"optimisation": "SGD", "perte": "hinge", "alpha": 0.0001},
        )]
        candidates["Random Forest"] = [(
            RandomForestClassifier(
                n_estimators=48, max_depth=16, max_samples=0.5, max_features="sqrt",
                class_weight="balanced_subsample", random_state=SEED, n_jobs=4,
            ),
            {"arbres": 48, "profondeur_max": 16, "fraction_par_arbre": 0.5},
        )]
    fitted = {}
    for name, configurations in candidates.items():
        results = []
        best_score = -np.inf
        # Les comparateurs utilisent la représentation choisie pour PLS-DA,
        # avec des paramètres fixés pour cette expérience.
        orders = matrices if name == "PLS-DA" else [fitted["PLS-DA"][1]["dérivée"]]
        for derivative in orders:
            matrix = matrices[derivative]
            for estimator, parameters in configurations:
                scores = cross_val_score(
                    estimator, matrix, target, cv=folds, scoring="f1_macro", error_score="raise",
                )
                trial = {"dérivée": derivative, **parameters, "f1_macro_cv": float(scores.mean())}
                results.append(trial)
                if trial["f1_macro_cv"] > best_score:
                    best_score, best_config, best_estimator = trial["f1_macro_cv"], trial, estimator
        model = clone(best_estimator).fit(matrices[best_config["dérivée"]], target)
        fitted[name] = (model, best_config, results, validation)
        if compare:
            print(f"{name} entraîné (F1 macro CV : {best_score:.3f})", flush=True)
    return fitted


def evaluation(reference, predicted, labels, positive=None):
    observed = np.unique(reference)
    averaged_labels = observed if positive is None else [positive]
    precision, recall, f1, _ = precision_recall_fscore_support(
        reference, predicted, labels=averaged_labels, average="macro", zero_division=0,
    )
    return {
        "classes": list(labels),
        "classes_présentes_au_test": observed.tolist(),
        "moyenne_precision_rappel_f1": "classe plastique" if positive else "macro sur les classes présentes",
        "matrice_confusion": confusion_matrix(reference, predicted, labels=labels).tolist(),
        "scores": {
            "accuracy": accuracy_score(reference, predicted),
            "precision": float(precision),
            "recall": float(recall),
            "f1": float(f1),
            "mcc": matthews_corrcoef(reference, predicted),
        },
        "métriques": classification_report(
            reference, predicted, labels=labels, output_dict=True, zero_division=0,
        ),
    }


def evaluate_models(model_name, detection, identification, spectra, reference, binary, classes):
    evaluations = {}
    detector, detect_config, detect_cv, detect_folds = detection[model_name]
    classifier, polymer_config, polymer_cv, polymer_folds = identification[model_name]
    detect_test = detector.predict(representation(spectra, detect_config["dérivée"]))
    polymers = classifier.predict(representation(spectra, polymer_config["dérivée"]))
    positive = reference != BACKGROUND
    predicted = np.where(detect_test == "plastique", polymers, BACKGROUND)
    evaluations["détection"] = {
        "configuration": detect_config, "validation_croisée": detect_cv, "plis": detect_folds,
    } | evaluation(binary, detect_test, DETECTION_LABELS, positive="plastique")
    evaluations["identification_sur_plastiques_annotés"] = {
        "configuration": polymer_config, "validation_croisée": polymer_cv, "plis": polymer_folds,
    } | evaluation(reference[positive], polymers[positive], classes)
    evaluations["chaîne_complète"] = evaluation(reference, predicted, [BACKGROUND, *classes])
    return evaluations, predicted


def render_maps(points, output, classes):
    maps_dir = output / "cartes"
    maps_dir.mkdir(exist_ok=True)
    polymer_colors = dict(zip(classes, plt.get_cmap("tab20").colors))
    for name, frame in points.groupby("carte", sort=True):
        fig, plots = plt.subplots(1, 3, figsize=(15, 5), layout="constrained")
        for axis, column, title in zip(
            plots[:2], ("reference", "prediction"), ("Annotations RaMPI", "Détection PLS-DA"),
        ):
            for label, color in ((BACKGROUND, "#d7dde3"), ("plastique", "#10637a")):
                mask = frame[column].eq(BACKGROUND)
                region = frame.loc[mask if label == BACKGROUND else ~mask]
                axis.scatter(region["x_um"], region["y_um"], s=8, c=color, label=label)
            axis.set(title=title, xlabel="X (µm)", ylabel="Y (µm)", aspect="equal")
            axis.invert_yaxis()
            axis.legend(loc="best")
        for label, region in frame.groupby("prediction", sort=True):
            color = polymer_colors.get(label, "#d7dde3")
            plots[2].scatter(region["x_um"], region["y_um"], s=8, c=[color], label=label)
        plots[2].set(title="Polymères prédits", xlabel="X (µm)", ylabel="Y (µm)", aspect="equal")
        plots[2].invert_yaxis()
        plots[2].legend(loc="best", fontsize="x-small")
        fig.suptitle(name)
        fig.savefig(maps_dir / f"{name}.png", dpi=150)
        plt.close(fig)


def run(directory: Path, output: Path, compare=False):
    audit, points, spectra = load_dataset(directory)
    reference = points["reference"].to_numpy(dtype=str)
    groups = points["groupe"].to_numpy(dtype=str)
    binary = np.where(reference == BACKGROUND, "fond", "plastique")
    classes = np.unique(reference[reference != BACKGROUND])
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    splits = (
        (train, test) for train, test in splitter.split(spectra, reference, groups)
        if set(reference[train]) == set(reference) and len(np.unique(binary[test])) == 2
    )
    holdout = next(splits, None)
    if holdout is None:
        raise ValueError("Aucune partition groupée ne couvre les classes requises.")
    train, test = holdout
    train_plastic = train[reference[train] != BACKGROUND]
    with threadpool_limits(limits=2):
        if compare:
            print("Détection plastique/fond", flush=True)
        detection = fit_models(
            spectra[train], binary[train], groups[train], compare,
        )
        if compare:
            print("Identification des polymères", flush=True)
        identification = fit_models(
            spectra[train_plastic], reference[train_plastic], groups[train_plastic], compare,
        )
        results = {
            name: evaluate_models(name, detection, identification, spectra[test],
                                  reference[test], binary[test], classes)
            for name in detection
        }
    plsda_results, predicted = results["PLS-DA"]
    detector, detect_config, *_ = detection["PLS-DA"]
    classifier, polymer_config, *_ = identification["PLS-DA"]
    map_points = points.iloc[test].assign(prediction=predicted)
    map_metrics = {}
    for name, frame in map_points.groupby("carte", sort=True):
        true = frame["reference"].ne(BACKGROUND)
        pred = frame["prediction"].ne(BACKGROUND)
        map_metrics[name] = {
            "spectres": len(frame),
            "iou_masque_plastique": float(jaccard_score(true, pred, zero_division=0)),
            "f1_masque_plastique": float(f1_score(true, pred, zero_division=0)),
        }
    report = {
        "source": "https://doi.org/10.5683/SP3/8UQQQN",
        "audit": audit,
        "prétraitement": {"grille_cm-1": [720, 1800, 2], "fenêtre_savgol": 11, "ordre_savgol": 3},
        "cartes_entraînement": sorted(points.iloc[train]["carte"].unique()),
        "cartes_test": sorted(map_points["carte"].unique()),
        "groupes_entraînement": sorted(np.unique(groups[train])),
        "groupes_test": sorted(np.unique(groups[test])),
        "spectres_entraînement": len(train),
        "spectres_test": len(test),
        **plsda_results,
        "localisation_par_carte": map_metrics,
    }
    output.mkdir(parents=True, exist_ok=True)
    if compare:
        report["comparaison"] = {name: evaluations for name, (evaluations, _) in results.items()}
        summary = [
            {"modèle": name, "évaluation": task, **data["scores"]}
            for name, (evaluations, _) in results.items()
            for task, data in evaluations.items()
        ]
        pd.DataFrame(summary).to_csv(output / "comparaison.csv", index=False, encoding="utf-8-sig")
    (output / "rapport.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    map_points.to_csv(output / "predictions_test.csv", index=False)
    joblib.dump({
        "grille": GRID, "détection": detector, "identification": classifier,
        "configuration_détection": detect_config, "configuration_identification": polymer_config,
    }, output / "plsda.joblib")
    render_maps(map_points, output, classes)
    print(f"{len(audit) - sum(entry['exclusion'] is not None for entry in audit)}/{len(audit)} cartes retenues.")
    print(f"Matrice de detection (fond, plastique) : {report['détection']['matrice_confusion']}")
    print(output / "rapport.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--compare", action="store_true", help="Évaluer aussi SVM linéaire et Random Forest.")
    arguments = parser.parse_args()
    run(arguments.data, arguments.output, arguments.compare)


if __name__ == "__main__":
    main()
