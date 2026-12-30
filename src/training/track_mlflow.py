"""Enregistrer dans MLflow le rapport local et le modèle candidat associé."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from os import getenv
from pathlib import Path

from dotenv import load_dotenv
import matplotlib.pyplot as plt
import mlflow
from mlflow.models import ModelSignature
from mlflow.tracking import MlflowClient
from mlflow.types.schema import Array, ColSpec, DataType, Schema
import numpy as np
from sklearn.metrics import ConfusionMatrixDisplay

from .mlflow_model import MLflowRamanModel
from .train import MODEL_NAME, REPORT_NAME


EXPERIMENT_NAME = "MicroPlastic-AI"
REGISTERED_MODEL = "microplastic-raman-classifier"


def log_validation_runs(report: dict) -> None:
    for index, result in enumerate(report["comparisons"], start=1):
        name = f"{index:02d} | {result['model']} | {result['representation']}"
        with mlflow.start_run(run_name=name, nested=True, tags={"phase": "validation"}):
            mlflow.log_params({
                "algorithm": result["model"],
                "representation": result["representation"],
                "folds": len(report["validation_folds"]),
                **result["parameters"],
            })
            mlflow.log_metrics({
                "cv_f1_macro": result["f1_macro_mean"],
                "cv_f1_macro_std": result["f1_macro_std"],
                "cv_accuracy": result["accuracy_mean"],
                "convergence_warnings": result["convergence_warnings"],
            })


def log_holdout(report: dict, report_path: Path) -> None:
    selected = report["selected"]
    holdout = report["holdout"]
    metrics = holdout["metrics"]
    mlflow.log_params({
        "algorithm": selected["model"],
        "representation": selected["representation"],
        **selected["parameters"],
        "training_spectra": report["training_count"],
        "test_spectra": report["holdout_count"],
        "folds": len(report["validation_folds"]),
        "fold_seed": report["fold_seed"],
        "training_seed": report["seed"],
    })
    mlflow.log_metrics({
        "cv_f1_macro": selected["f1_macro_mean"],
        "test_accuracy": metrics["accuracy"],
        "test_f1_macro": metrics["macro avg"]["f1-score"],
        "test_precision_macro": metrics["macro avg"]["precision"],
        "test_recall_macro": metrics["macro avg"]["recall"],
    })
    mlflow.log_artifact(str(report_path), artifact_path="evaluation")

    fig, ax = plt.subplots(figsize=(5.5, 4.5), layout="constrained")
    try:
        ConfusionMatrixDisplay(
            np.asarray(holdout["confusion_matrix"]), display_labels=holdout["labels"],
        ).plot(ax=ax, cmap="Blues", colorbar=False)
        ax.set(title="Résultats sur la partition de test", xlabel="Matériau prédit", ylabel="Matériau réel")
        mlflow.log_figure(fig, "evaluation/confusion_matrix.png")
    finally:
        plt.close(fig)


def register_candidate(client: MlflowClient, model_path: Path) -> str:
    signature = ModelSignature(
        inputs=Schema([
            ColSpec(Array(DataType.double), "raman_shift"),
            ColSpec(Array(DataType.double), "intensity"),
        ]),
        outputs=Schema([ColSpec(DataType.string, "material")]),
    )
    packages = ("mlflow", "joblib", "numpy", "pandas", "scipy", "scikit-learn")
    project_sources = Path(__file__).resolve().parents[1]
    logged = mlflow.pyfunc.log_model(
        name="raman-classifier",
        python_model=MLflowRamanModel(),
        artifacts={"classifier": str(model_path)},
        code_paths=[str(project_sources)],
        pip_requirements=[f"{package}=={version(package)}" for package in packages],
        signature=signature,
    )
    registered = mlflow.register_model(logged.model_uri, REGISTERED_MODEL)
    client.set_model_version_tag(REGISTERED_MODEL, registered.version, "status", "candidate")
    client.set_model_version_tag(REGISTERED_MODEL, registered.version, "evaluation_partition", "provisional")
    return registered.version


def track(tracking_uri: str, report_path: Path, model_path: Path) -> tuple[str, str]:
    report_bytes = report_path.read_bytes()
    report = json.loads(report_bytes)
    if sha256(model_path.read_bytes()).hexdigest() != report["model_sha256"]:
        raise ValueError("Le modèle local ne correspond pas au rapport d’entraînement.")
    fingerprint = sha256(report_bytes).hexdigest()

    mlflow.set_tracking_uri(tracking_uri)
    experiment = mlflow.set_experiment(EXPERIMENT_NAME)
    client = MlflowClient()
    previous = client.search_runs(
        [experiment.experiment_id],
        filter_string=f"tags.training_report_sha256 = '{fingerprint}' AND tags.export_status = 'complete'",
        max_results=1,
    )
    if previous:
        return previous[0].info.run_id, previous[0].data.tags["candidate_version"]

    with mlflow.start_run(
        experiment_id=experiment.experiment_id,
        run_name="Évaluation du modèle retenu",
        tags={
            "phase": "holdout",
            "training_report_sha256": fingerprint,
            "gold_sha256": report["gold_sha256"],
            "evaluation_partition": "provisional",
        },
    ) as run:
        log_holdout(report, report_path)
        candidate_version = register_candidate(client, model_path)
        log_validation_runs(report)
        mlflow.set_tags({"candidate_version": candidate_version, "export_status": "complete"})
        return run.info.run_id, candidate_version


def default_tracking_uri() -> str:
    load_dotenv(".env")
    port = getenv("MLFLOW_HOST_PORT", "5000")
    return getenv("MLFLOW_TRACKING_URI", f"http://127.0.0.1:{port}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=Path("models") / REPORT_NAME)
    parser.add_argument("--model", type=Path, default=Path("models") / MODEL_NAME)
    parser.add_argument("--tracking-uri", default=default_tracking_uri())
    args = parser.parse_args()
    run_id, candidate = track(args.tracking_uri, args.report, args.model)
    print(f"Run MLflow : {run_id}")
    print(f"Modèle candidat : {REGISTERED_MODEL}, version {candidate}")


if __name__ == "__main__":
    main()
