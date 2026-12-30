"""Réponses de l’API de classification Raman."""

from datetime import datetime

from pydantic import BaseModel


class Prediction(BaseModel):
    id: int
    filename: str
    material: str
    model_name: str
    model_version: int
    created_at: datetime


class SpectrumCurve(BaseModel):
    raman_shift: list[float]
    intensity: list[float]


class SpectrumPreview(BaseModel):
    raw: SpectrumCurve
    processed: SpectrumCurve


class PredictionResult(Prediction):
    spectrum: SpectrumPreview | None = None
