import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from .config import HISTORY_PATH, DISCLAIMER, DISCLAIMER_VERSION, MAX_HISTORY_ENTRIES


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    return value


def build_snapshot(profile, session, results, costs, replacement=None, replacement_source=None,
                   threshold=None, model_version=None, replacement_name=None):
    return {
        "id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "device_type": profile.device_type, "category": profile.category,
        "brand": profile.brand, "model": profile.model,
        "answers": {feature: session.answers.get(feature) for feature in session.feature_names},
        "question_order": list(session.asked_order), "question_count": len(session.asked_order),
        "answered_count": session.answered_count, "coverage": session.coverage,
        "predictions": results,
        "costs": {name: None if cost is None else {"min": cost[0], "max": cost[1], "estimate": cost[2]}
                  for name, cost in costs.items()},
        "replacement_price": replacement, "replacement_source": replacement_source, "replacement_name": replacement_name,
        "threshold_percent": threshold,
        "model_version": model_version,
        "disclaimer_version": DISCLAIMER_VERSION, "disclaimer": DISCLAIMER,
    }


class HistoryService:
    def __init__(self, path=HISTORY_PATH):
        self.path = Path(path)

    def read_all(self):
        if not self.path.exists():
            return []
        text = self.path.read_text(encoding="utf-8")
        if not text.strip():
            return []
        try:
            data = json.loads(text)
            if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
                raise ValueError("Isi riwayat harus berupa daftar catatan.")
            return data
        except ValueError:
            stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
            self.backup_path = self.path.with_name(f"{self.path.stem}.rusak-{stamp}{self.path.suffix}")
            os.replace(self.path, self.backup_path)
            return []

    def add(self, record):
        rows = self.read_all()
        if len(rows) >= MAX_HISTORY_ENTRIES:
            raise RuntimeError(f"Riwayat sudah berisi {MAX_HISTORY_ENTRIES} analisis. Hapus beberapa di Log Analisis dulu.")
        rows.append(json_safe(record))
        self._write(rows)
        return rows[-1]

    def update(self, record_id, record):
        rows = self.read_all()
        for index, row in enumerate(rows):
            if row.get("id") == record_id:
                updated = dict(json_safe(record))
                updated["id"] = record_id
                updated["timestamp"] = row.get("timestamp", updated.get("timestamp"))
                updated["updated_at"] = datetime.now(timezone.utc).isoformat()
                rows[index] = updated
                self._write(rows)
                return updated
        return None

    def get(self, record_id):
        return next((row for row in self.read_all() if row.get("id") == record_id), None)

    def filter(self, query=""):
        q = query.casefold().strip()
        return [r for r in self.read_all() if not q or q in json.dumps(r, ensure_ascii=False).casefold()]

    def delete(self, record_id):
        rows = self.read_all()
        kept = [r for r in rows if r.get("id") != record_id]
        if len(rows) == len(kept):
            return False
        self._write(kept)
        return True

    def _write(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(json_safe(rows), ensure_ascii=False, indent=2, allow_nan=False)
        fd, temp_name = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
