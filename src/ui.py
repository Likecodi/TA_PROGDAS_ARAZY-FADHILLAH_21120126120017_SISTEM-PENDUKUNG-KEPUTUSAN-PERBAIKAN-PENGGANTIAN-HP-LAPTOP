from datetime import datetime
from html import escape
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QStackedWidget,
                               QLineEdit, QComboBox, QTextEdit, QListWidget, QListWidgetItem, QMessageBox, QScrollArea)
from .analysis_page import AnalysisPage, MODEL_COLORS, MODEL_TITLES, clear_layout, cost_chart, cost_items, fault_label
from .config import DEVICE_LABELS, DISCLAIMER, MIN_WINDOW_SIZE
from .data_service import DataService, format_rupiah
from .history_service import HistoryService
from .model_service import ModelService
from .widgets import bar_chart, legend_row, make_card, make_label


def pretty_time(value):
    try:
        return datetime.fromisoformat(str(value)).astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(value or "-")


PAGES = ("Analisis", "Log Analisis", "Informasi Model")


class MainWindow(QMainWindow):
    def __init__(self, data_service=None, model_service=None, history_service=None):
        super().__init__()
        self.setWindowTitle("RepairCalc — Analisis Perangkat")
        self.setMinimumSize(*MIN_WINDOW_SIZE)
        self.resize(1180, 760)
        self.data = data_service or DataService()
        self.models = model_service or ModelService()
        self.history = history_service or HistoryService()
        shell = QWidget()
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setCentralWidget(shell)
        sidebar = QVBoxLayout()
        sidebar.setContentsMargins(12, 0, 12, 12)
        sidebar.addWidget(make_label("REPAIRCALC", "brand", wrap=False))
        self.stack = QStackedWidget()
        self.pages, self.nav_buttons = {}, {}
        builders = {"Analisis": self._build_analysis, "Log Analisis": self._build_history,
                    "Informasi Model": self._build_model_info}
        for name in PAGES:
            button = QPushButton(name)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, n=name: self.navigate(n))
            sidebar.addWidget(button)
            self.nav_buttons[name] = button
            self.pages[name] = builders[name]()
            self.stack.addWidget(self.pages[name])
        sidebar.addStretch()
        side = QWidget()
        side.setLayout(sidebar)
        side.setFixedWidth(200)
        layout.addWidget(side)
        layout.addWidget(self.stack, 1)
        self.current_page = "Analisis"
        self.navigate("Analisis")

    def navigate(self, name):
        if (self.current_page == "Analisis" and name != "Analisis" and self.analysis.has_unsaved()
                and not self.analysis.ask("Pindah halaman?", "Ada jawaban atau hasil yang belum disimpan. "
                                          "Sesi tetap dipertahankan jika kamu kembali ke Analisis.", "Pindah", "Tetap di sini")):
            name = self.current_page
        self.current_page = name
        self.stack.setCurrentWidget(self.pages[name])
        for key, button in self.nav_buttons.items():
            button.setChecked(key == name)
        if name == "Log Analisis":
            self.refresh_history()
        if name == "Informasi Model":
            self.refresh_model_info()

    # ---------- Analisis ----------
    def _build_analysis(self):
        self.analysis = AnalysisPage(self.data, self.models, self.history)
        self.analysis.analysis_saved.connect(self.refresh_history)
        return self.analysis

    # ---------- Log Analisis ----------
    def _build_history(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addWidget(make_label("Log Analisis", "heading"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Cari jenis perangkat, kategori, merek, model, atau hasil")
        self.search.textChanged.connect(self.refresh_history)
        layout.addWidget(self.search)
        row = QHBoxLayout()
        self.history_list = QListWidget()
        self.history_list.currentItemChanged.connect(self.show_history_detail)
        row.addWidget(self.history_list, 2)
        detail = QVBoxLayout()
        self.history_detail = QTextEdit()
        self.history_detail.setReadOnly(True)
        detail.addWidget(self.history_detail, 3)
        detail.addWidget(self._chart_card("Perbandingan biaya", "chart_host"), 2)
        self.resume_button = QPushButton("Lanjutkan analisis terpilih")
        self.resume_button.setObjectName("primary")
        self.resume_button.setEnabled(False)
        self.resume_button.clicked.connect(self.resume_history)
        detail.addWidget(self.resume_button)
        delete = QPushButton("Hapus analisis terpilih")
        delete.setObjectName("quiet")
        delete.clicked.connect(self.delete_history)
        detail.addWidget(delete)
        row.addLayout(detail, 3)
        layout.addLayout(row)
        self.history_message = make_label("", "warn")
        layout.addWidget(self.history_message)
        return page

    def refresh_history(self):
        self.history_list.clear()
        self.history_message.setText("")
        try:
            records = self.history.filter(self.search.text())
        except Exception as exc:
            self.history_message.setText(f"Riwayat belum bisa dibuka: {exc}")
            return
        if not records:
            self.history_detail.setPlainText("Belum ada analisis tersimpan." if not self.search.text() else "Tidak ada yang cocok.")
        for record in reversed(records):
            when = pretty_time(record.get("timestamp"))
            kind = DEVICE_LABELS.get(record.get("device_type"), record.get("device_type", ""))
            label = " · ".join(part for part in (when, kind, record.get("category", ""), f"{record.get('brand', '')} {record.get('model', '')}".strip()) if part)
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, record.get("id"))
            self.history_list.addItem(item)

    def resume_history(self):
        item = self.history_list.currentItem()
        record = item and self.history.get(item.data(Qt.ItemDataRole.UserRole))
        if record and self.analysis.resume(record):
            self.navigate("Analisis")

    def show_history_detail(self, current, previous=None):
        clear_layout(self.chart_host)
        self.resume_button.setEnabled(current is not None)
        if not current:
            return
        record = self.history.get(current.data(Qt.ItemDataRole.UserRole))
        if not record:
            return
        self.history_detail.setHtml(describe_record(record))
        estimates = {name: record_cost(record, name) for name in MODEL_TITLES}
        self.chart_host.addWidget(cost_chart(cost_items(estimates, record.get("replacement_price"))))

    def delete_history(self):
        item = self.history_list.currentItem()
        if item and QMessageBox.question(self, "Konfirmasi hapus", "Hapus analisis terpilih?") == QMessageBox.StandardButton.Yes:
            self.history.delete(item.data(Qt.ItemDataRole.UserRole))
            self.refresh_history()
            self.resume_button.setEnabled(False)
            self.history_detail.clear()
            clear_layout(self.chart_host)

    # ---------- Informasi Model ----------
    def _chart_card(self, title, host_name):
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.addWidget(make_label(title, "accentText"))
        host = QVBoxLayout()
        setattr(self, host_name, host)
        layout.addLayout(host)
        layout.addStretch(1)
        return card

    def _build_model_info(self):
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(make_label("Informasi Model", "heading"))
        head.addStretch()
        self.info_device = QComboBox()
        for kind, label in DEVICE_LABELS.items():
            self.info_device.addItem(label, kind)
        self.info_device.currentIndexChanged.connect(self.refresh_model_info)
        head.addWidget(self.info_device)
        layout.addLayout(head)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.info_stats = {}
        for key, title in (("features", "Gejala"), ("classes", "Kemungkinan kerusakan"),
                           ("trained", "Terakhir dilatih"), ("sklearn", "scikit-learn")):
            card = make_card()
            card_layout = QVBoxLayout(card)
            self.info_stats[key] = make_label("", "statValue", wrap=False)
            card_layout.addWidget(self.info_stats[key])
            card_layout.addWidget(make_label(title, "hint"))
            stats.addWidget(card)
        layout.addLayout(stats)

        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(self._chart_card("Ketepatan per skenario", "info_chart_host"), 3)
        side = QVBoxLayout()
        side.setSpacing(14)
        for name, text in MODEL_NOTES.items():
            card = make_card()
            card_layout = QVBoxLayout(card)
            title = make_label(MODEL_TITLES[name], "modelTitle")
            title.setProperty("model", name)
            card_layout.addWidget(title)
            card_layout.addWidget(make_label(text))
            side.addWidget(card)
        self.info_notes = make_label("", "muted")
        notes_card = make_card()
        QVBoxLayout(notes_card).addWidget(self.info_notes)
        side.addWidget(notes_card)
        side.addStretch(1)
        row.addLayout(side, 2)
        layout.addLayout(row)

        self.info_faults = make_label("", "muted")
        faults_card = make_card()
        faults_layout = QVBoxLayout(faults_card)
        faults_layout.addWidget(make_label("Kerusakan yang dikenali", "accentText"))
        faults_layout.addWidget(self.info_faults)
        layout.addWidget(faults_card)
        layout.addStretch(1)
        page = QScrollArea()
        page.setWidgetResizable(True)
        page.setWidget(body)
        return page

    def refresh_model_info(self):
        kind = self.info_device.currentData()
        clear_layout(self.info_chart_host)
        try:
            meta = self.models.metadata(kind)
        except Exception as exc:
            self.info_notes.setText(f"Informasi model belum bisa ditampilkan. Pastikan file model ada di folder models/. Detail: {exc}")
            return
        self.info_stats["features"].setText(str(len(meta.get("feature_names", []))))
        self.info_stats["classes"].setText(str(len(meta.get("class_names", []))))
        self.info_stats["trained"].setText(pretty_time(meta.get("training_timestamp")))
        self.info_stats["sklearn"].setText(str(meta.get("sklearn_version") or "-"))
        self.info_chart_host.addWidget(legend_row([(title, MODEL_COLORS[name]) for name, title in MODEL_TITLES.items()]))
        self.info_chart_host.addWidget(accuracy_chart(meta))
        notes = ["Angka berasal dari data sintetis (gejala dibuat untuk latihan), bukan akurasi di dunia nyata. "
                 "Persentase di halaman hasil juga tidak dikalibrasi."]
        adaptive = [scenario_accuracy(meta, name, "adaptive_like") for name in MODEL_TITLES]
        if any(value is not None and value < 0.6 for value in adaptive):
            notes.append("Ketepatan pada alur ±20 pertanyaan masih rendah; jawab lebih banyak bila bisa.")
        self.info_notes.setText("\n\n".join(notes))
        self.info_faults.setText(", ".join(fault_label(name) for name in meta.get("class_names", [])))


MODEL_NOTES = {
    "decision_tree": "Mengikuti rangkaian pertanyaan Ya/Tidak, jadi mudah dijelaskan. Lebih sensitif bila banyak jawaban Tidak yakin.",
    "naive_bayes": "Menghitung peluang tiap gejala untuk setiap kerusakan. Lebih tahan terhadap jawaban yang kosong.",
}
SCENARIOS = (("full", "Semua jawaban lengkap"), ("missing_20pct", "20% jawaban hilang"),
             ("missing_35pct", "35% jawaban hilang"), ("missing_50pct", "50% jawaban hilang"),
             ("adaptive_like", "Alur ±20 pertanyaan"))


def scenario_accuracy(meta, model, key):
    scores = meta.get("metrics_full_input" if key == "full" else "metrics_partial_input", {}).get(model, {})
    return (scores if key == "full" else scores.get(key, {})).get("accuracy")


def accuracy_chart(meta):
    series = []
    for name, title in MODEL_TITLES.items():
        values = []
        for key, _ in SCENARIOS:
            accuracy = scenario_accuracy(meta, name, key)
            values.append(None if accuracy is None else accuracy * 100)
        series.append((title, MODEL_COLORS[name], values))
    return bar_chart([label for _, label in SCENARIOS], series, "Akurasi (%)", lambda v: f"{v:.0f}%", x_max=100,
                     label_width=170, label_inside=True)


def record_cost(record, model_name):
    cost = (record.get("costs") or {}).get(model_name)
    return cost.get("estimate") if cost else None


def describe_record(record):
    rows = [f"<h3>{escape(DEVICE_LABELS.get(record.get('device_type'), ''))} · {escape(str(record.get('category') or '-'))}</h3>"]
    brand = f"{record.get('brand', '')} {record.get('model', '')}".strip()
    if brand:
        rows.append(f"<p>Perangkat: {escape(brand)}</p>")
    if record.get("updated_at"):
        rows.append(f"<p>Terakhir diperbarui: {escape(pretty_time(record['updated_at']))}</p>")
    rows.append(f"<p>{record.get('question_count', 0)} pertanyaan dijawab · versi model: {escape(pretty_time(record.get('model_version')))}</p>")
    for name, title in MODEL_TITLES.items():
        prediction = (record.get("predictions", {}).get(name) or {}).get("prediction")
        cost = record_cost(record, name)
        cost_text = format_rupiah(cost) if cost is not None else "belum tersedia"
        rows.append(f"<p><b>{title}:</b> {escape(fault_label(prediction or '-'))} · perkiraan perbaikan {cost_text}</p>")
    price = record.get("replacement_price")
    source = {"manual": "isian sendiri", "market": record.get("replacement_name") or "data pasar"}.get(record.get("replacement_source"), "belum diisi")
    rows.append(f"<p>Harga pengganti: {format_rupiah(price) if price is not None else 'belum diisi'} ({source})</p>")
    answers = record.get("answers", {})
    yes = [k for k, v in answers.items() if v == 1]
    rows.append(f"<p>Jawaban Ya ({len(yes)}): {escape(', '.join(yes)) or '-'}</p>")
    rows.append(f"<p><i>{escape(record.get('disclaimer') or DISCLAIMER)}</i></p>")
    return "".join(rows)
