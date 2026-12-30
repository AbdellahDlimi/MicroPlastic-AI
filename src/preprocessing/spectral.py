"""Prétraitement des intensités Raman sur une grille fixe en cm⁻¹."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.signal import savgol_filter
from scipy.sparse import diags
from scipy.sparse.linalg import spsolve


GRID_START = 204
GRID_END = 1998
GRID_STEP = 2
SMOOTHING_WINDOW = 11
SMOOTHING_ORDER = 3

FloatArray = NDArray[np.float64]
Normalization = Literal["vector", "snv"]


@dataclass(frozen=True)
class SpectralStages:
    interpolated: FloatArray
    baseline: FloatArray
    corrected: FloatArray
    smoothed: FloatArray
    normalized: FloatArray


def common_grid() -> FloatArray:
    """Retourner la grille de départ, incluse dans les axes du corpus audité."""
    return np.arange(GRID_START, GRID_END + 1, GRID_STEP, dtype=np.float64)


def _finite_vector(values: ArrayLike, name: str, minimum_size: int = 2) -> FloatArray:
    vector = np.asarray(values, dtype=np.float64)
    if vector.ndim != 1 or vector.size < minimum_size or not np.isfinite(vector).all():
        raise ValueError(f"{name} doit être un vecteur d’au moins {minimum_size} valeurs finies.")
    return vector


def interpolate_spectrum(axis: ArrayLike, intensity: ArrayLike, grid: ArrayLike) -> FloatArray:
    """Trier les couples déplacement-intensité et interpoler sans extrapolation."""
    shifts = _finite_vector(axis, "L’axe Raman")
    values = _finite_vector(intensity, "L’intensité")
    target = _finite_vector(grid, "La grille cible")
    if shifts.size != values.size:
        raise ValueError("L’axe et les intensités doivent avoir la même longueur.")

    order = np.argsort(shifts)
    shifts = shifts[order]
    if np.any(np.diff(shifts) <= 0):
        raise ValueError("L’axe Raman contient des positions répétées.")
    if np.any(np.diff(target) <= 0):
        raise ValueError("La grille cible doit être strictement croissante.")
    if target[0] < shifts[0] or target[-1] > shifts[-1]:
        raise ValueError("La grille cible dépasse la plage mesurée du spectre.")
    return np.interp(target, shifts, values[order])


def estimate_baseline(
    intensity: ArrayLike, *, smoothness: float = 1e5, asymmetry: float = 0.01,
    iterations: int = 10,
) -> FloatArray:
    """Estimer le fond par moindres carrés asymétriques (AsLS)."""
    values = _finite_vector(intensity, "L’intensité", minimum_size=3)
    if not np.isfinite(smoothness) or smoothness <= 0:
        raise ValueError("Le paramètre de lissage du fond doit être fini et positif.")
    if not 0 < asymmetry < 0.5 or iterations < 1:
        raise ValueError("AsLS exige une asymétrie entre 0 et 0,5 et au moins une itération.")

    size = values.size
    differences = diags([1.0, -2.0, 1.0], [0, 1, 2], shape=(size - 2, size), format="csc")
    penalty = (smoothness * (differences.T @ differences)).tocsc()
    weights = np.ones(size)
    for _ in range(iterations):
        baseline = spsolve(diags(weights, format="csc") + penalty, weights * values)
        # Donner moins de poids aux pics situés au-dessus du fond estimé.
        weights = np.where(values > baseline, asymmetry, 1 - asymmetry)
    return baseline


def normalize_intensity(intensity: ArrayLike, method: Normalization = "vector") -> FloatArray:
    values = _finite_vector(intensity, "L’intensité")
    scale = np.max(np.abs(values))
    if scale == 0:
        raise ValueError("Un spectre nul ne peut pas être normalisé.")
    values = values / scale
    if method == "vector":
        return values / np.linalg.norm(values)
    if method == "snv":
        deviation = values.std()
        if deviation == 0:
            raise ValueError("La normalisation SNV exige une intensité variable.")
        return (values - values.mean()) / deviation
    raise ValueError(f"Méthode de normalisation inconnue : {method}")


def preprocess_spectrum(
    axis: ArrayLike, intensity: ArrayLike, grid: ArrayLike,
    *, normalization: Normalization = "vector",
) -> SpectralStages:
    """Appliquer le pipeline de départ et conserver les étapes pour la comparaison."""
    target = _finite_vector(grid, "La grille cible", minimum_size=SMOOTHING_WINDOW)
    steps = np.diff(target)
    if not np.allclose(steps, steps[0], rtol=1e-8, atol=0):
        raise ValueError("Le lissage Savitzky-Golay exige un pas constant.")
    interpolated = interpolate_spectrum(axis, intensity, target)
    if np.all(interpolated == interpolated[0]):
        raise ValueError("L’intensité est constante sur la grille cible.")

    baseline = estimate_baseline(interpolated)
    corrected = interpolated - baseline
    smoothed = savgol_filter(corrected, SMOOTHING_WINDOW, SMOOTHING_ORDER, mode="interp")
    normalized = normalize_intensity(smoothed, normalization)
    return SpectralStages(interpolated, baseline, corrected, smoothed, normalized)
