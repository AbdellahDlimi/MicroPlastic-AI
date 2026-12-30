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
