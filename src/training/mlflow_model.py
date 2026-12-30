"""Interface MLflow pour prédire les matériaux à partir d’intensités Raman brutes."""

import joblib
from mlflow.pyfunc import PythonModel
import pandas as pd


class MLflowRamanModel(PythonModel):
    def load_context(self, context):
        self.model = joblib.load(context.artifacts["classifier"])

    def predict(self, context, model_input: pd.DataFrame, params=None) -> pd.DataFrame:
        spectra = list(zip(model_input["raman_shift"], model_input["intensity"], strict=True))
        return pd.DataFrame({"material": self.model.predict(spectra)}, index=model_input.index)
