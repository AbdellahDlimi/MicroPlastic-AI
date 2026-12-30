"""Prédire le matériau d’un spectre et conserver le résultat."""

from contextlib import asynccontextmanager
from os import getenv
from pathlib import PurePosixPath
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
import mlflow
import pandas as pd
from psycopg2 import Error as DatabaseError

from src.training.track_mlflow import REGISTERED_MODEL, default_tracking_uri

from .database import database_ready, init_history, recent_predictions, store_prediction
from .schemas import Prediction, PredictionResult
from .spectrum import MAX_UPLOAD_BYTES, preview_spectrum, read_upload


@asynccontextmanager
async def lifespan(app: FastAPI):
    mlflow.set_tracking_uri(default_tracking_uri())
    model_version = int(getenv("API_MODEL_VERSION", "2"))
    if model_version < 1:
        raise ValueError("API_MODEL_VERSION doit être un entier positif.")

    app.state.model = mlflow.pyfunc.load_model(f"models:/{REGISTERED_MODEL}/{model_version}")
    app.state.model_version = model_version
    init_history()
    yield


app = FastAPI(title="MicroPlastic-AI", description="Classification de spectres Raman", lifespan=lifespan)


@app.get("/health")
def health(request: Request) -> dict:
    try:
        database_ready()
    except DatabaseError as error:
        raise HTTPException(status_code=503, detail="PostgreSQL est indisponible.") from error
    return {"status": "ok", "model_name": REGISTERED_MODEL, "model_version": request.app.state.model_version}


@app.post("/predict", status_code=201, response_model_exclude_none=True)
def predict(
    request: Request,
    file: Annotated[UploadFile, File(description="Spectre Raman TXT ou CSV, jusqu’à 1 Mio")],
    include_spectrum: Annotated[bool, Query(description="Inclure les courbes à afficher")] = False,
) -> PredictionResult:
    path = PurePosixPath((file.filename or "").replace("\\", "/"))
    extension = path.suffix.lower()
    if extension not in {".txt", ".csv"}:
        raise HTTPException(status_code=415, detail="Choisir un fichier TXT ou CSV.")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Le fichier dépasse la limite de 1 Mio.")

    try:
        axis, intensities = read_upload(data, extension)
        frame = pd.DataFrame({"raman_shift": [axis], "intensity": [intensities]})
        material = str(request.app.state.model.predict(frame)["material"].iat[0])
        spectrum = preview_spectrum(axis, intensities) if include_spectrum else None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    try:
        row = store_prediction(path.name, material, REGISTERED_MODEL, request.app.state.model_version)
    except DatabaseError as error:
        raise HTTPException(status_code=503, detail="Impossible d’enregistrer la prédiction.") from error
    return PredictionResult(**row, spectrum=spectrum)


@app.get("/predictions")
def history(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[Prediction]:
    try:
        return [Prediction(**row) for row in recent_predictions(limit, before_id)]
    except DatabaseError as error:
        raise HTTPException(status_code=503, detail="L’historique est indisponible.") from error
