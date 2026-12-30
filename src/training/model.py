"""Modèle Raman exportable et représentation des spectres à l’inférence."""

from dataclasses import dataclass

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.cross_decomposition import PLSRegression
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from ..features.extraction import PEAK_COLUMNS, extract_features
from ..preprocessing.spectral import preprocess_spectrum


def feature_columns(grid) -> dict[str, list[str]]:
    intensities = [f"raman_{shift:g}_cm_1" for shift in grid]
    return {
        "intensities": intensities,
        "derivative_1": [f"d1_{shift:g}_cm_1" for shift in grid],
        "derivative_2": [f"d2_{shift:g}_cm_1" for shift in grid],
        "peaks": list(PEAK_COLUMNS),
        "pca": intensities,
    }


class PLSDA(ClassifierMixin, BaseEstimator):
    """Régression PLS sur les classes encodées, puis choix du score maximal."""

    def __init__(self, n_components: int = 2):
        self.n_components = n_components

    def fit(self, X, y):
        self.classes_, indices = np.unique(y, return_inverse=True)
        targets = np.eye(len(self.classes_))[indices]
        self.regressor_ = PLSRegression(n_components=self.n_components, max_iter=5000).fit(X, targets)
        self.n_features_in_ = self.regressor_.n_features_in_
        return self

    def predict(self, X):
        check_is_fitted(self, "regressor_")
        return self.classes_[self.regressor_.predict(X).argmax(axis=1)]


@dataclass
class RamanModel:
    estimator: Pipeline
    representation: str
    grid: np.ndarray

    def transform_spectra(self, spectra) -> np.ndarray:
        intensities = np.stack([
            preprocess_spectrum(axis, intensity, self.grid).normalized
            for axis, intensity in spectra
        ])
        if self.representation in {"intensities", "pca"}:
            return intensities
        first, second, peaks = extract_features(intensities, self.grid)
        return {"derivative_1": first, "derivative_2": second, "peaks": peaks}[self.representation]

    def predict(self, spectra) -> np.ndarray:
        return self.estimator.predict(self.transform_spectra(spectra))
