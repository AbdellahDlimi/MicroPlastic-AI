"""Lire les deux colonnes d’un spectre Raman reçu par l’API."""

import csv
from math import isfinite
from unicodedata import normalize

import numpy as np

from src.preprocessing.spectral import common_grid, preprocess_spectrum

from .schemas import SpectrumCurve, SpectrumPreview

MAX_UPLOAD_BYTES = 1024 * 1024
SHIFT_HEADERS = {"raman_shift", "wavenumber", "deplacement_raman", "nombre_d_onde"}
INTENSITY_HEADERS = {"intensity", "intensite"}


def header_name(value: str) -> str:
    return "_".join(normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode().split())


def read_upload(data: bytes, extension: str) -> tuple[list[float], list[float]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("Le fichier doit être encodé en UTF-8.") from error

    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Le fichier ne contient aucune mesure.")
    decimal_comma = extension == ".csv" and ";" in lines[0]
    if extension == ".csv":
        rows = csv.reader(lines, delimiter=";" if decimal_comma else ",", strict=True)
    else:
        rows = (line.split() for line in lines)

    axis, intensities = [], []
    try:
        for number, fields in enumerate(rows, start=1):
            if len(fields) != 2:
                raise ValueError(f"Ligne {number} : deux colonnes sont attendues.")
            shift, intensity = fields
            if number == 1 and header_name(shift) in SHIFT_HEADERS and header_name(intensity) in INTENSITY_HEADERS:
                continue
            if decimal_comma:
                shift, intensity = shift.replace(",", "."), intensity.replace(",", ".")
            try:
                x, y = float(shift), float(intensity)
            except ValueError as error:
                raise ValueError(f"Ligne {number} : les deux valeurs doivent être numériques.") from error
            if not isfinite(x) or not isfinite(y):
                raise ValueError(f"Ligne {number} : les deux valeurs doivent être finies.")
            axis.append(x)
            intensities.append(y)
    except csv.Error as error:
        raise ValueError("Le fichier CSV est mal formé.") from error

    if len(axis) < 2:
        raise ValueError("Le spectre doit contenir au moins deux points.")
    return axis, intensities


def preview_spectrum(axis: list[float], intensity: list[float]) -> SpectrumPreview:
    grid = common_grid()
    processed = preprocess_spectrum(axis, intensity, grid).normalized
    order = np.argsort(axis)
    shifts = np.asarray(axis)[order]
    values = np.asarray(intensity)[order]
    if len(shifts) > 2000:
        # Garder les extrêmes de chaque intervalle pour préserver les pics affichés.
        groups = np.array_split(np.arange(1, len(shifts) - 1), 999)
        extrema = [[group[values[group].argmin()], group[values[group].argmax()]] for group in groups]
        keep = np.unique(np.r_[0, np.asarray(extrema).ravel(), len(shifts) - 1])
        shifts = shifts[keep]
        values = values[keep]
    return SpectrumPreview(
        raw=SpectrumCurve(raman_shift=shifts.tolist(), intensity=values.tolist()),
        processed=SpectrumCurve(raman_shift=grid.tolist(), intensity=processed.tolist()),
    )
