import joblib
import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from .config import MODEL_FILES


class MissingAsIndicator(BaseEstimator, TransformerMixin):
    """Jawaban kosong (NaN) -> 0, ditambah kolom penanda 'hilang' per fitur. Dipakai notebook dan aplikasi."""

    def fit(self, X, y=None):
        self.n_features_in_ = X.shape[1]
        return self

    def transform(self, X):
        values = np.asarray(X, dtype=float)
        missing = np.isnan(values)
        return np.hstack([np.where(missing, 0.0, values), missing.astype(float)])


class ModelService:
    REQUIRED_MODELS = ("decision_tree", "naive_bayes")

    def __init__(self, model_files=None):
        self.model_files = model_files or MODEL_FILES
        self.bundles = {}

    def load(self, device_type):
        if device_type not in self.model_files:
            raise ValueError("Jenis perangkat tidak dikenal.")
        try:
            bundle = joblib.load(self.model_files[device_type])
        except Exception as exc:
            raise RuntimeError(f"Model {device_type} tidak dapat dimuat. Jalankan notebook training untuk memperbarui model. Detail: {exc}") from exc
        if bundle.get("device_type") != device_type or not all(name in bundle.get("models", {}) for name in self.REQUIRED_MODELS):
            raise ValueError("Bundle model tidak sesuai jenis perangkat atau estimator tidak lengkap.")
        self.bundles[device_type] = bundle
        return bundle

    def metadata(self, device_type):
        return (self.bundles.get(device_type) or self.load(device_type))["metadata"]

    def version(self, device_type):
        meta = self.metadata(device_type)
        return meta.get("model_version") or meta.get("training_timestamp")

    def predict(self, device_type, frame):
        bundle = self.bundles.get(device_type) or self.load(device_type)
        if list(frame.columns) != bundle["metadata"].get("feature_names", []):
            raise ValueError("Nama atau urutan fitur input tidak sesuai dengan schema model.")
        results = {}
        for name in self.REQUIRED_MODELS:
            model = bundle["models"][name]
            probabilities = model.predict_proba(frame)[0]
            classes = model.named_steps["classifier"].classes_
            results[name] = {"prediction": str(model.predict(frame)[0]),
                             "probabilities": {str(c): float(p) for c, p in zip(classes, probabilities)}}
        return results
