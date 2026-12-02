import json
import re
from pathlib import Path
import pandas as pd
from .config import (WORKBOOK_PATH, REFERENCE_PATH, DEVICE_SHEETS, TARGET_COLUMN, CATEGORIES, DEVICE_LABELS,
                     WIDE_RANGE_FACTOR)
from .questionnaire import class_profile


class DeviceProfile:
    device_type = ""

    def __init__(self, brand="", model="", category=""):
        self.brand = brand
        self.model = model
        self.category = category
        if category not in CATEGORIES.get(self.device_type, []):
            raise ValueError(f"Kategori '{category}' tidak berlaku untuk {self.display_name()}.")

    def display_name(self):
        return DEVICE_LABELS.get(self.device_type, "Perangkat")

    def label(self):
        return f"{self.display_name()} · {self.category}"


class HPProfile(DeviceProfile):
    device_type = "hp"


class LaptopProfile(DeviceProfile):
    device_type = "laptop"


def to_number(value):
    if isinstance(value, str):
        value = value.replace("Rp", "").replace(" ", "")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", value):
            value = value.replace(".", "")
        value = value.replace(",", ".")
    number = pd.to_numeric(value, errors="coerce")
    return None if pd.isna(number) else float(number)


def format_rupiah(amount):
    return "Rp" + f"{amount:,.0f}".replace(",", ".")


def describe_cost(cost):
    if cost is None:
        return {"headline": "Belum tersedia", "range": "", "note": ""}
    low, high, mid = cost
    span = f"kisaran {format_rupiah(low)} – {format_rupiah(high)}"
    notes = []
    if low == high:
        headline, span = f"Sekitar {format_rupiah(mid)}", ""
        notes.append("berdasarkan harga mulai")
    elif mid == low:
        headline = f"Mulai dari {format_rupiah(mid)}"
    else:
        headline = f"Perkiraan {format_rupiah(mid)}"
    if high > WIDE_RANGE_FACTOR * low:
        notes.append("rentang lebar; gunakan perkiraan tengah sebagai acuan awal")
    return {"headline": headline, "range": span, "note": "; ".join(notes).capitalize() + ("." if notes else "")}


def parse_cost_rows(rows, device_type):
    """Ubah baris biaya dari JSON menjadi {(jenis, kategori, kerusakan): (min, max, tengah)} dan daftar masalah."""
    costs, problems = {}, []
    for row in rows:
        category = " ".join(str(row.get("category", "")).split())
        fault = " ".join(str(row.get("fault", "")).split())
        low, high, mid = (to_number(row.get(key)) for key in ("min", "max", "estimate"))
        key = (device_type, category.casefold(), fault.casefold())
        name = f"{device_type}/{category}/{fault}"
        if None in (low, high, mid):
            problems.append(f"Angka biaya bukan angka: {name}.")
        elif min(low, high, mid) < 0:
            problems.append(f"Angka biaya negatif: {name}.")
        elif not low <= mid <= high:
            problems.append(f"Urutan min <= estimate <= max dilanggar: {name}.")
        elif key in costs:
            problems.append(f"Baris biaya ganda: {name}.")
        else:
            costs[key] = (low, high, mid)
    return costs, problems


def pick_market_options(rows, category):
    """Tiga saran perangkat pengganti untuk satu kategori: termurah, menengah, dan termahal."""
    valid = [row for row in rows if row.get("category") == category and to_number(row.get("price")) is not None]
    valid.sort(key=lambda row: row["price"])
    if not valid:
        return []
    picks = [("Termurah", valid[0]), ("Menengah", valid[len(valid) // 2]), ("Termahal", valid[-1])]
    options = []
    for label, row in picks:
        if all(row is not option["row"] for option in options):
            options.append({"label": label, "row": row})
    return [{"label": o["label"], "name": f"{o['row']['brand']} {o['row']['series']}", "spec": o["row"]["spec"],
             "price": float(o["row"]["price"])} for o in options]


def check_cost_coverage(costs, device_type, class_names):
    return [f"Belum ada biaya untuk {device_type}/{category}/{fault}."
            for category in CATEGORIES[device_type] for fault in class_names
            if (device_type, category.casefold(), fault.casefold()) not in costs]


class DataService:
    """Membaca nama fitur dan profil gejala dari workbook, serta biaya dan harga pasar dari data/reference_data.json."""

    def __init__(self, workbook_path=WORKBOOK_PATH, reference_path=REFERENCE_PATH):
        self.workbook_path = Path(workbook_path)
        self._profiles = {}
        self.costs, self.market, self.cost_problems = self.load_reference(Path(reference_path))

    def feature_names(self, device_type):
        if device_type not in DEVICE_SHEETS:
            raise ValueError("Jenis perangkat tidak dikenal.")
        frame = pd.read_excel(self.workbook_path, sheet_name=DEVICE_SHEETS[device_type], nrows=0)
        if TARGET_COLUMN not in frame.columns:
            raise ValueError(f"Kolom target {TARGET_COLUMN} tidak ditemukan pada workbook.")
        return [str(name) for name in frame.columns if name != TARGET_COLUMN]

    def symptom_profile(self, device_type):
        if device_type not in self._profiles:
            frame = pd.read_excel(self.workbook_path, sheet_name=DEVICE_SHEETS[device_type])
            self._profiles[device_type] = class_profile(frame.drop(columns=[TARGET_COLUMN]), frame[TARGET_COLUMN])
        return self._profiles[device_type]

    def load_reference(self, path):
        """Biaya dan harga pasar. Bila berkas hilang atau rusak, diagnosis tetap jalan tanpa angka biaya."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return {}, {}, [f"Data biaya dan harga pasar tidak dapat dibaca ({exc})."]
        costs, problems = {}, []
        for device_type in DEVICE_SHEETS:
            found, issues = parse_cost_rows(data.get("repair_cost", {}).get(device_type, []), device_type)
            costs.update(found)
            problems.extend(issues)
        return costs, data.get("market_price", {}), problems

    def cost_lookup(self, device_type, category, fault_class):
        key = (device_type, str(category).strip().casefold(), str(fault_class).strip().casefold())
        return self.costs.get(key)

    def market_options(self, device_type, category):
        return pick_market_options(self.market.get(device_type, []), category)
