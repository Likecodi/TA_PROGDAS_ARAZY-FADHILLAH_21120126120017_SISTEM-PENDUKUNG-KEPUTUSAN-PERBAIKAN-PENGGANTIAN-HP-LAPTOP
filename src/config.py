from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
MODELS_DIR = PROJECT_ROOT / "models"
WORKBOOK_PATH = DATA_DIR / "Dataset_Tugas_Akhir.xlsx"
HISTORY_PATH = DATA_DIR / "analysis_history.json"
REFERENCE_PATH = DATA_DIR / "reference_data.json"
DEVICE_SHEETS = {"hp": "HP_Diagnosis", "laptop": "Laptop_Diagnosis"}
TARGET_COLUMN = "Fault_Class"
CATEGORIES = {"hp": ["Android", "iOS"], "laptop": ["Windows", "Mac"]}
DEVICE_LABELS = {"hp": "HP", "laptop": "Laptop"}
NOT_APPLICABLE_NOTES = {("laptop", "Mac", "Touchscreen"): "Tidak berlaku untuk MacBook (MacBook tidak punya layar sentuh)."}
WIDE_RANGE_FACTOR = 5
MODEL_FILES = {"hp": MODELS_DIR / "hp_models.joblib", "laptop": MODELS_DIR / "laptop_models.joblib"}
INITIAL_QUESTIONS = 5
DETAIL_QUESTIONS = 10
ANTICIPATION_QUESTIONS = 5
TARGET_QUESTIONS = INITIAL_QUESTIONS + DETAIL_QUESTIONS + ANTICIPATION_QUESTIONS
SOFT_LIMIT_QUESTIONS = 25
MAX_HISTORY_ENTRIES = 500
MIN_ANSWERED = 5
SAME_ANSWER_LIMIT = 10
DISCLAIMER_VERSION = "1"
DISCLAIMER = ("Estimasi biaya adalah perkiraan berdasarkan data publik harga servis di Indonesia dan dapat berbeda "
              "dari harga sebenarnya, tergantung tipe perangkat, kualitas suku cadang, dan tempat servis. "
              "Hasil diagnosis membantu pengambilan keputusan dan tidak menggantikan pemeriksaan teknisi.")

MIN_WINDOW_SIZE = (1100, 680)
MASCOT_DIR = PROJECT_ROOT / "assets" / "mascot"
MASCOT_STATES = ("idle", "thinking", "curious", "happy", "worried")
ANSWER_LABELS = {1: "Ya", 0: "Tidak", None: "Tidak yakin"}
COLORS = {"bg": "#0B0B10", "surface": "#21151B", "surface_alt": "#2B1B23", "border": "#3A2530",
          "accent": "#A3213A", "accent_hover": "#C42A47", "accent_text": "#FF5C77",
          "text": "#F2E9EC", "muted": "#B9A9B0", "success": "#3DDC97", "warn": "#F5B544", "cyan": "#4FD1E8"}
MASCOT_LINES = {
    "start": "Oke, kita cek pelan-pelan ya. Jawab sebisamu saja.",
    "yes": ["Oke, dicatat.", "Baik, terima kasih.", "Siap, lanjut ya."],
    "no": ["Oke, dicatat.", "Baik, lanjut ya.", "Terima kasih, lanjut."],
    "unknown": ["Tidak masalah kalau belum yakin.", "Boleh dilewati, kita lanjut."],
    "back": "Silakan jawab lagi, boleh diubah.",
    "resume": "Oke, kita lanjutkan dari jawaban sebelumnya ya.",
    "result": "Ini hasil sementaranya. Ingat, ini perkiraan, bukan keputusan akhir.",
    "result_few": "Jawabanmu masih sedikit, jadi hasil ini belum terlalu bisa diandalkan.",
    "result_differ": "Dua model punya pendapat berbeda. Sebaiknya periksakan ke teknisi.",
    "thinking": "Sebentar ya, aku hitung dulu.",
}
FAULT_LABELS = {
    "IC_Charging": "Chip pengisian daya", "Battery": "Baterai", "Charging_Connector": "Port pengisian daya",
    "Software": "Sistem / perangkat lunak", "Speaker": "Speaker", "Camera": "Kamera", "IC_PA": "Chip sinyal (IC PA)",
    "IC_Power": "Chip daya (IC Power)", "eMMC": "Memori internal (eMMC)", "LCD": "Layar (LCD)",
    "Touchpad": "Touchpad", "RAM_Memory": "Memori (RAM)", "Keyboard": "Keyboard", "DC_Power_Jack": "Colokan charger",
    "Storage_Drive": "Penyimpanan (hard disk / SSD)", "Touchscreen": "Layar sentuh",
    "Display_Flex_Backlight": "Kabel layar / lampu layar", "Cooling_Fan_System": "Kipas dan pendingin",
    "Operating_System": "Sistem operasi", "AC_Adapter": "Adaptor charger", "LCD_Panel": "Panel layar (LCD)",
    "Motherboard_Power_Circuit": "Rangkaian daya papan utama", "USB_Port": "Port USB", "Speaker_Audio": "Speaker / audio",
}
