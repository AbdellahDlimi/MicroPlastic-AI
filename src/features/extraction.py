"""Calculer les dérivées et les descripteurs de pics de chaque spectre."""

import numpy as np
from numpy.typing import ArrayLike
from scipy.signal import find_peaks


BAND_LIMITS = (204, 600, 1000, 1400, 1998)
PEAK_COLUMNS = tuple(
    f"peak_{low}_{high}_{metric}"
    for low, high in zip(BAND_LIMITS, BAND_LIMITS[1:])
    for metric in ("count", "position", "height", "prominence")
)


def extract_features(intensity: ArrayLike, grid: ArrayLike):
    """Renvoyer les dérivées d’ordres 1 et 2 et 16 descripteurs de pics."""
    values = np.asarray(intensity, dtype=np.float64)
    axis = np.asarray(grid, dtype=np.float64)
    if values.ndim != 2 or axis.ndim != 1 or axis.size < 3 or values.shape[1] != axis.size:
        raise ValueError("La matrice doit contenir une valeur par position de la grille.")
    if not np.isfinite(values).all() or not np.isfinite(axis).all() or np.any(np.diff(axis) <= 0):
        raise ValueError("Les valeurs doivent être finies et la grille strictement croissante.")
    if axis[0] != BAND_LIMITS[0] or axis[-1] != BAND_LIMITS[-1]:
        raise ValueError("La grille doit couvrir les bandes utilisées pour l’analyse des pics.")

    first = np.gradient(values, axis, axis=1, edge_order=2)
    second = np.gradient(first, axis, axis=1, edge_order=2)
    descriptors = np.zeros((len(values), len(PEAK_COLUMNS)))
    for row_index, row in enumerate(values):
        peaks, properties = find_peaks(row, prominence=0.02 * np.ptp(row))
        positions = axis[peaks]
        prominences = properties["prominences"]
        for band, (low, high) in enumerate(zip(BAND_LIMITS, BAND_LIMITS[1:])):
            in_band = (positions >= low) & (positions < high)
            candidates = np.flatnonzero(in_band)
            if candidates.size:
                strongest = candidates[np.argmax(prominences[candidates])]
                start = band * 4
                descriptors[row_index, start:start + 4] = (
                    candidates.size, positions[strongest], row[peaks[strongest]], prominences[strongest],
                )
    return first, second, descriptors
