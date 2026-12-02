"""Ubah sheet 3-6 workbook (biaya perbaikan dan harga pasar) menjadi data/reference_data.json.

Pemakaian:
    python export_json.py
    python export_json.py file_harga_pasar.xlsx   (bila sheet pasar ada di berkas lain)
"""
import json
import sys
from pathlib import Path
import pandas as pd
from src.config import REFERENCE_PATH, WORKBOOK_PATH
from src.data_service import to_number

COST_SHEETS = {"hp": "HP_Repair_Cost", "laptop": "Laptop_Repair_Cost"}
MARKET_SHEETS = {"hp": "HP_Market_Price", "laptop": "Laptop_Market_Price"}
OS_NAMES = {"Android": "Android", "iOS": "iOS", "Windows": "Windows", "macOS": "Mac"}


def read_sheet(path, sheet):
    return pd.read_excel(path, sheet_name=sheet)


def whole(value):
    number = to_number(value)
    return int(number) if number is not None and number == int(number) else number


def cost_rows(frame):
    rows = []
    for _, row in frame.iterrows():
        rows.append({"category": str(row["Kategori"]).strip(), "fault": str(row["Fault_Class"]).strip(),
                     "min": whole(row["Harga_Min"]), "max": whole(row["Harga_Max"]),
                     "estimate": whole(row["Nilai_Tengah"])})
    return rows


def market_rows(frame):
    rows = []
    for _, row in frame.iterrows():
        spec = str(row["Spesifikasi"]).strip()
        category = next((name for word, name in OS_NAMES.items() if spec.endswith(word)), "")
        rows.append({"category": category, "brand": str(row["Brand"]).strip(), "series": str(row["Seri"]).strip(),
                     "spec": spec, "price": whole(row["Harga"])})
    return rows


def main():
    market_path = Path(sys.argv[1]) if len(sys.argv) > 1 else WORKBOOK_PATH
    data = {"repair_cost": {}, "market_price": {}}
    for device, sheet in COST_SHEETS.items():
        data["repair_cost"][device] = cost_rows(read_sheet(WORKBOOK_PATH, sheet))
    for device, sheet in MARKET_SHEETS.items():
        data["market_price"][device] = market_rows(read_sheet(market_path, sheet))
    REFERENCE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Tersimpan: {REFERENCE_PATH}")
    for device in COST_SHEETS:
        print(f"  {device}: {len(data['repair_cost'][device])} baris biaya, {len(data['market_price'][device])} baris harga pasar")


if __name__ == "__main__":
    main()
