import random
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLineEdit, QToolButton,
                               QStackedWidget, QProgressBar, QScrollArea, QDialog, QMessageBox, QButtonGroup, QSizePolicy)
from .config import (CATEGORIES, DEVICE_LABELS, TARGET_QUESTIONS, SOFT_LIMIT_QUESTIONS, MIN_ANSWERED, COLORS,
                     MASCOT_LINES, FAULT_LABELS, NOT_APPLICABLE_NOTES, ANSWER_LABELS, DISCLAIMER)
from .data_service import HPProfile, LaptopProfile, check_cost_coverage, describe_cost, format_rupiah, to_number
from .history_service import build_snapshot
from .questionnaire import Questionnaire
from .widgets import MascotPanel, ProbabilityList, ReviewDialog, bar_chart, make_card, make_label

SETUP, DIAGNOSIS, RESULT = 0, 1, 2
MODEL_TITLES = {"decision_tree": "Decision Tree", "naive_bayes": "Naive Bayes"}
MODEL_COLORS = {"decision_tree": COLORS["accent_text"], "naive_bayes": COLORS["cyan"]}
ANSWER_TONES = {1: "yes", 0: "no", None: "unknown"}


def fault_label(name):
    return FAULT_LABELS.get(name, name)


def top_predictions(probabilities, count=3):
    return sorted((probabilities or {}).items(), key=lambda item: item[1], reverse=True)[:count]


def cost_chart(items):
    return bar_chart([name for name, _, _ in items],
                     [("Biaya", [color for _, _, color in items], [None if v is None else v / 1e6 for _, v, _ in items])],
                     "Juta rupiah", lambda v: f"Rp{v:.2f} jt".replace(".", ","), label_width=170)


def cost_items(estimates, replacement):
    items = [(f"Perbaikan {title}", estimates.get(name), MODEL_COLORS[name]) for name, title in MODEL_TITLES.items()]
    return items + [("Harga pengganti", replacement, COLORS["success"])]


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget:
            widget.setParent(None)
            widget.deleteLater()


class AnalysisPage(QWidget):
    analysis_saved = Signal()

    def __init__(self, data, models, history):
        super().__init__()
        self.data, self.models, self.history = data, models, history
        self.profile = self.session = self.device_type = self.category = None
        self._current = None
        self._results, self._costs = {}, {}
        self._market_choice = None
        self._saved = False
        self._resume = self._restore_pending = None
        self.cost_problems = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stages = QStackedWidget()
        root.addWidget(self.stages)
        for build in (self._build_setup, self._build_diagnosis, self._build_result):
            self.stages.addWidget(build())
        for key, action in (("1", lambda: self.answer(1)), ("2", lambda: self.answer(0)),
                            ("3", lambda: self.answer(None)), ("Backspace", self.go_back)):
            QShortcut(QKeySequence(key), self, activated=lambda a=action: self.stages.currentIndex() == DIAGNOSIS and a())

    # ---------- tampilan ----------
    def _build_setup(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(20)
        self.setup_panel = MascotPanel("Halo! Pilih dulu perangkat yang mau dicek, ya.")
        layout.addWidget(self.setup_panel, 2)
        card = make_card()
        column = QVBoxLayout(card)
        column.setContentsMargins(32, 28, 32, 28)
        column.setSpacing(12)
        column.addWidget(make_label("Mulai diagnosis", "heading"))
        column.addWidget(make_label("Kamu hanya perlu menjawab Ya, Tidak, atau Tidak yakin.", "muted"))
        column.addSpacing(10)
        column.addWidget(make_label("1. Jenis perangkat", "accentText"))
        device_row = QHBoxLayout()
        self.device_group, self.device_buttons = QButtonGroup(self), {}
        for kind, label in DEVICE_LABELS.items():
            button = self._choice_button(label, "choice", lambda k=kind: self.choose_device(k))
            self.device_group.addButton(button)
            self.device_buttons[kind] = button
            device_row.addWidget(button)
        column.addLayout(device_row)
        self.category_title = make_label("2. Kategori", "accentText")
        column.addWidget(self.category_title)
        category_row = QHBoxLayout()
        self.category_group, self.category_buttons = QButtonGroup(self), {}
        for name in sorted({c for cats in CATEGORIES.values() for c in cats}):
            button = self._choice_button(name, "choiceSmall", lambda n=name: self.choose_category(n))
            self.category_group.addButton(button)
            self.category_buttons[name] = button
            category_row.addWidget(button)
        column.addLayout(category_row)
        self.category_note = make_label("", "muted")
        column.addWidget(self.category_note)
        self.fold = QToolButton()
        self.fold.setObjectName("fold")
        self.fold.setCheckable(True)
        self.fold.toggled.connect(self._toggle_details)
        column.addWidget(self.fold, alignment=Qt.AlignmentFlag.AlignLeft)
        self.details = QWidget()
        details_layout = QVBoxLayout(self.details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        self.brand, self.model = QLineEdit(), QLineEdit()
        self.brand.setPlaceholderText("Merek, mis. Samsung (boleh dikosongkan)")
        self.model.setPlaceholderText("Model, mis. Galaxy A15 (boleh dikosongkan)")
        details_layout.addWidget(self.brand)
        details_layout.addWidget(self.model)
        column.addWidget(self.details)
        self.setup_notice = make_label("", "warn")
        column.addWidget(self.setup_notice)
        column.addStretch(1)
        self.start_button = QPushButton("Mulai diagnosis")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_diagnosis)
        column.addWidget(self.start_button)
        layout.addWidget(card, 5)
        self._toggle_details(False)
        self._show_categories(None)
        self.start_button.setEnabled(False)
        return page

    def _choice_button(self, text, name, action):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setCheckable(True)
        button.clicked.connect(lambda checked=False: action())
        return button

    def _build_diagnosis(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(20)
        self.diag_panel = MascotPanel()
        layout.addWidget(self.diag_panel, 2)
        card = make_card()
        column = QVBoxLayout(card)
        column.setContentsMargins(32, 24, 32, 24)
        column.setSpacing(12)
        top = QHBoxLayout()
        self.chip = make_label("", "chip", wrap=False)
        self.phase_label = make_label("", "phase", wrap=False)
        self.counter = make_label("", "muted", wrap=False)
        top.addWidget(self.chip)
        top.addWidget(self.phase_label)
        top.addStretch()
        top.addWidget(self.counter)
        column.addLayout(top)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, TARGET_QUESTIONS)
        column.addWidget(self.progress)
        column.addSpacing(10)
        self.question_label = make_label("", "question")
        self.help_label = make_label("", "help")
        self.example_label = make_label("", "example")
        for label in (self.question_label, self.help_label, self.example_label):
            column.addWidget(label)
        column.addStretch(1)
        answers = QHBoxLayout()
        answers.setSpacing(12)
        self.answer_buttons = []
        for value, label in ANSWER_LABELS.items():
            button = QPushButton(label)
            button.setObjectName("answer")
            button.setProperty("tone", ANSWER_TONES[value])
            button.clicked.connect(lambda checked=False, v=value: self.answer(v))
            answers.addWidget(button)
            self.answer_buttons.append(button)
        column.addLayout(answers)
        column.addWidget(make_label("Pintasan: 1 = Ya · 2 = Tidak · 3 = Tidak yakin · Backspace = Kembali", "hint"))
        self.finish_hint = make_label("", "warn")
        column.addWidget(self.finish_hint)
        bottom = QHBoxLayout()
        self.back_button = QPushButton("Kembali")
        self.review_button = QPushButton("Tinjau jawaban")
        self.finish_button = QPushButton("Akhiri diagnosis")
        for button, action in ((self.back_button, self.go_back), (self.review_button, self.review_answers),
                               (self.finish_button, self.finish_diagnosis)):
            button.setObjectName("quiet")
            button.clicked.connect(action)
        bottom.addWidget(self.back_button)
        bottom.addStretch()
        bottom.addWidget(self.review_button)
        bottom.addWidget(self.finish_button)
        column.addLayout(bottom)
        layout.addWidget(card, 5)
        return page

    def _build_result(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(20)
        self.result_panel = MascotPanel()
        layout.addWidget(self.result_panel, 2)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 12, 0)
        column.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(make_label("Hasil diagnosis", "heading"))
        head.addStretch()
        self.result_chip = make_label("", "chip", wrap=False)
        head.addWidget(self.result_chip)
        column.addLayout(head)
        self.result_info = make_label("", "muted")
        self.result_warning = make_label("", "warn")
        column.addWidget(self.result_info)
        column.addWidget(self.result_warning)
        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.model_cards = {name: self._build_model_card(name, title) for name, title in MODEL_TITLES.items()}
        for widgets in self.model_cards.values():
            cards.addWidget(widgets["card"])
        column.addLayout(cards)
        column.addWidget(make_label("Persentase adalah keluaran model dari data latih buatan, bukan akurasi untuk kasusmu. "
                                    "Kedua model berjalan sendiri-sendiri dan tidak digabung.", "hint"))
        chart_card = make_card()
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(18, 14, 18, 14)
        chart_layout.addWidget(make_label("Perbandingan biaya", "accentText"))
        self.chart_host = QVBoxLayout()
        chart_layout.addLayout(self.chart_host)
        column.addWidget(chart_card)
        compare = make_card()
        compare_layout = QVBoxLayout(compare)
        compare_layout.setContentsMargins(18, 14, 18, 14)
        compare_layout.addWidget(make_label("Bandingkan dengan harga pengganti (opsional)", "accentText"))
        self.market_title = make_label("Saran perangkat pengganti dari data pasar (klik untuk memakai harganya):", "hint")
        compare_layout.addWidget(self.market_title)
        self.market_row = QHBoxLayout()
        self.market_row.setSpacing(10)
        self.market_group = QButtonGroup(self)
        compare_layout.addLayout(self.market_row)
        self.replacement, self.threshold = QLineEdit(), QLineEdit()
        self.replacement.setPlaceholderText("Atau isi harga pengganti sendiri, mis. 3500000")
        self.threshold.setPlaceholderText("Ambang pribadi dalam persen, mis. 50 (opsional)")
        self.replacement.textChanged.connect(self._on_price_edited)
        self.threshold.textChanged.connect(self.refresh_comparison)
        compare_layout.addWidget(self.replacement)
        compare_layout.addWidget(self.threshold)
        self.comparison_label = make_label("", "muted")
        compare_layout.addWidget(self.comparison_label)
        column.addWidget(compare)
        self.cost_notice = make_label("", "warn")
        column.addWidget(self.cost_notice)
        column.addWidget(make_label(DISCLAIMER, "hint"))
        actions = QHBoxLayout()
        self.save_button = QPushButton("Simpan analisis")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self.save_analysis)
        self.new_button = QPushButton("Diagnosis baru")
        self.new_button.setObjectName("quiet")
        self.new_button.clicked.connect(self.new_diagnosis)
        self.save_status = make_label("", "success", wrap=False)
        for widget in (self.save_button, self.new_button, self.save_status):
            actions.addWidget(widget)
        actions.addStretch()
        column.addLayout(actions)
        column.addStretch(1)
        scroll.setWidget(body)
        layout.addWidget(scroll, 5)
        return page

    def _build_model_card(self, name, title):
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(6)
        widgets = {"card": card, "top": ProbabilityList(name)}
        for key, style in (("name", "answerName"), ("cost", "accentText"), ("range", "muted"), ("note", "hint"), ("na", "warn")):
            widgets[key] = make_label("", style)
        title_label = make_label(title, "modelTitle")
        title_label.setProperty("model", name)
        layout.addWidget(title_label)
        layout.addWidget(widgets["name"])
        layout.addSpacing(6)
        layout.addWidget(make_label("Tiga kemungkinan teratas", "hint"))
        layout.addWidget(widgets["top"])
        layout.addSpacing(8)
        layout.addWidget(make_label("Perkiraan biaya perbaikan", "hint"))
        for key in ("cost", "range", "note", "na"):
            layout.addWidget(widgets[key])
        layout.addStretch(1)
        return widgets

    # ---------- tahap persiapan ----------
    def _toggle_details(self, opened):
        self.details.setVisible(opened)
        self.fold.setText(("▾" if opened else "▸") + " Detail opsional (merek dan model)")

    def _show_categories(self, kind):
        visible = CATEGORIES.get(kind, [])
        self.category_title.setVisible(kind is not None)
        self.category_note.setVisible(kind is not None)
        self.category_group.setExclusive(False)
        for name, button in self.category_buttons.items():
            button.setVisible(name in visible)
            button.setChecked(False)
        self.category_group.setExclusive(True)
        self.category_note.setText({"hp": "iOS berarti iPhone. Android mencakup HP lainnya.",
                                    "laptop": "Mac berarti MacBook. Windows mencakup laptop non-Apple."}.get(kind, ""))

    def choose_device(self, kind):
        self.device_type, self.category = kind, None
        self._show_categories(kind)
        self.start_button.setEnabled(False)

    def choose_category(self, name):
        self.category = name
        self.start_button.setEnabled(True)

    def start_diagnosis(self):
        if self.device_type is None or self.category is None:
            return
        self.setup_notice.setText("")
        profile_cls = HPProfile if self.device_type == "hp" else LaptopProfile
        try:
            self.profile = profile_cls(self.brand.text().strip(), self.model.text().strip(), self.category)
            features = self.data.feature_names(self.device_type)
            bundle = self.models.load(self.device_type)
        except Exception as exc:
            self.setup_notice.setText(f"Diagnosis belum bisa dimulai: {exc}")
            return
        session = Questionnaire(features, self.device_type, self.data.symptom_profile(self.device_type))
        self._begin(self.profile, session, bundle, MASCOT_LINES["start"])

    def _begin(self, profile, session, bundle, line, resume=None):
        self.profile, self.session = profile, session
        self._saved, self._results, self._costs = False, {}, {}
        self._resume = self._restore_pending = resume
        self.cost_problems = self.data.cost_problems + check_cost_coverage(
            self.data.costs, session.device_type, bundle["metadata"]["class_names"])
        self.chip.setText(profile.label())
        self.diag_panel.speak(line, "idle")
        self.stages.setCurrentIndex(DIAGNOSIS)
        self.render_question()

    def resume(self, record):
        if self.has_unsaved() and not self.ask("Ganti sesi yang berjalan?", "Ada jawaban atau hasil yang belum disimpan. "
                                                "Melanjutkan analisis tersimpan akan menggantinya.", "Ganti", "Batal"):
            return False
        device = record.get("device_type")
        profile_cls = HPProfile if device == "hp" else LaptopProfile
        try:
            profile = profile_cls(record.get("brand", ""), record.get("model", ""), record.get("category", ""))
            features = self.data.feature_names(device)
            bundle = self.models.load(device)
        except Exception as exc:
            self.tell("Analisis belum bisa dilanjutkan", str(exc))
            return False
        session = Questionnaire(features, device, self.data.symptom_profile(device))
        saved = record.get("answers", {})
        session.asked_order = [f for f in record.get("question_order", []) if f in features]
        session.answers = {f: saved.get(f) for f in session.asked_order}
        if session.available() is None:
            self.tell("Tidak ada pertanyaan tersisa", "Semua pertanyaan untuk analisis ini sudah dijawab atau batas pertanyaan "
                      "sudah tercapai, jadi tidak ada yang bisa dilanjutkan.")
            return False
        self.device_type, self.category = device, profile.category
        self._begin(profile, session, bundle, MASCOT_LINES["resume"], resume=record)
        self._saved = True
        return True

    # ---------- tahap diagnosis ----------
    def render_question(self):
        session = self.session
        self._current = session.available()
        asked = len(session.asked_order)
        self.diag_panel.progress_text.setText(f"{session.answered_count} jawaban Ya/Tidak tercatat")
        self.progress.setValue(min(asked, TARGET_QUESTIONS))
        blocker = session.result_blocker()
        self.finish_button.setEnabled(blocker is None)
        self.finish_button.setToolTip(blocker or "")
        self.finish_hint.setText(blocker if asked >= MIN_ANSWERED else "")
        self.phase_label.setText(session.phase)
        self.review_button.setEnabled(asked > 0)
        for button in self.answer_buttons:
            button.setEnabled(self._current is not None)
        if self._current is None:
            self.counter.setText(f"{asked} pertanyaan terjawab")
            self.question_label.setText("Pertanyaan sudah cukup, terima kasih.")
            self.help_label.setText(f"Batas pertanyaan ({SOFT_LIMIT_QUESTIONS}) tercapai atau semua sudah dijawab. "
                                    + ("Ubah jawabanmu lewat Tinjau jawaban agar bisa dianalisis." if blocker else
                                       "Tekan Akhiri diagnosis untuk melihat hasil, atau Tinjau jawaban untuk mengubahnya."))
            self.example_label.setText("")
            return
        question = session.question(self._current)
        self.counter.setText(f"Pertanyaan {asked + 1} dari ±{TARGET_QUESTIONS}")
        self.question_label.setText(question["text"])
        self.help_label.setText(question["help"])
        self.example_label.setText(f"Contoh: {question['example']}" if question["example"] else "")

    def answer(self, value):
        if self.session is None or self._current is None:
            return
        self.session.answer(self._current, value)
        if self.session.is_same_answer_spam():
            self.reject_same_answers()
            return
        self._saved = False
        self.diag_panel.speak(random.choice(MASCOT_LINES[ANSWER_TONES[value]]), "thinking")
        QTimer.singleShot(350, lambda: self.stages.currentIndex() == DIAGNOSIS
                          and self.diag_panel.mascot.set_state("curious" if value == 1 else "idle"))
        self.render_question()
        self._offer_finish_at_limits()

    def reject_same_answers(self):
        self.tell("Jawabannya sama semua", "Semua jawabanmu sama, jadi ini bukan analisis yang sebenarnya. "
                  "Kita mulai dari awal ya. Jawab sesuai kondisi perangkatmu.")
        self.reset()
        self.setup_panel.speak("Ayo coba lagi, jawab sesuai kondisi perangkatmu ya.", "worried")

    def _offer_finish_at_limits(self):
        if self.session.result_blocker():
            return
        limit = self.session.limit_state()
        if limit["soft_limit_reached"]:
            text = f"Sudah {SOFT_LIMIT_QUESTIONS} pertanyaan, itu batas maksimum. Lihat hasil sekarang?"
        elif limit["target_reached"]:
            text = f"Sudah {TARGET_QUESTIONS} pertanyaan, biasanya cukup untuk perkiraan awal. Mau lihat hasil sekarang?"
        else:
            return
        if self.ask("Lihat hasil?", text, "Lihat hasil", "Lanjut menjawab"):
            self.show_results()

    def go_back(self):
        if self.session is not None and self.session.undo():
            self.diag_panel.speak(MASCOT_LINES["back"], "idle")
            self.render_question()
        elif self.stages.currentIndex() == DIAGNOSIS:
            self.stages.setCurrentIndex(SETUP)

    def review_answers(self):
        if self.session is None or not self.session.asked_order:
            return
        dialog = ReviewDialog(self.session.review(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            changes = dialog.changes()
            for feature, value in changes.items():
                self.session.answer(feature, value)
            if changes:
                self._saved = False
            self.render_question()

    def finish_diagnosis(self):
        if self.session.result_blocker():
            return
        if self.ask("Akhiri diagnosis?", f"Kamu sudah menjawab {self.session.answered_count} pertanyaan dengan Ya atau Tidak. "
                    "Lihat hasilnya sekarang?", "Lihat hasil", "Lanjut menjawab"):
            self.show_results()

    def tell(self, title, text):
        QMessageBox.information(self, title, text)

    def ask(self, title, text, yes_text, no_text):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        yes = box.addButton(yes_text, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(no_text, QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    # ---------- tahap hasil ----------
    def show_results(self):
        blocker = self.session.result_blocker()
        if blocker:
            self.finish_hint.setText(blocker)
            return
        try:
            self._results = self.models.predict(self.session.device_type, self.session.input_frame())
        except Exception as exc:
            QMessageBox.warning(self, "Hasil belum bisa dihitung", f"Model belum bisa dipakai: {exc}")
            return
        self._costs = {name: self.data.cost_lookup(self.session.device_type, self.profile.category, result["prediction"])
                       for name, result in self._results.items()}
        self._saved = False
        self.result_chip.setText(self.profile.label())
        for name, widgets in self.model_cards.items():
            self._fill_model_card(widgets, self._results[name], self._costs[name])
        self._fill_market_options()
        self.replacement.clear()
        self.threshold.clear()
        if self._restore_pending:
            self._restore_inputs(self._restore_pending)
            self._restore_pending = None
        self.save_status.setText("")
        self.save_button.setText("Perbarui analisis" if self._resume else "Simpan analisis")
        self.save_button.setEnabled(True)
        self.cost_notice.setText(" ".join(self.cost_problems[:2]))
        self._fill_summary()
        self.refresh_comparison()
        self.stages.setCurrentIndex(RESULT)

    def _restore_inputs(self, record):
        price = record.get("replacement_price")
        if price is not None:
            self.replacement.setText(str(int(price)))
            if record.get("replacement_source") == "market":
                options = self.data.market_options(self.session.device_type, self.profile.category)
                for option, button in zip(options, self.market_group.buttons()):
                    if option["name"] == record.get("replacement_name") and option["price"] == price:
                        button.setChecked(True)
                        self._market_choice = option
                        break
        if record.get("threshold_percent") is not None:
            self.threshold.setText(f"{record['threshold_percent']:g}")

    def _fill_summary(self):
        session = self.session
        differ = self._results["decision_tree"]["prediction"] != self._results["naive_bayes"]["prediction"]
        few = session.answered_count < MIN_ANSWERED * 2 or session.coverage < 0.2
        self.result_info.setText(f"{len(session.asked_order)} pertanyaan dijawab · {session.answered_count} Ya/Tidak · "
                                 f"{session.unknown_count} gejala belum diketahui")
        warnings = []
        if few:
            warnings.append("Informasi yang tersedia masih sedikit, jadi hasil bisa kurang tepat.")
        if differ:
            warnings.append("Kedua model memberi hasil berbeda; sebaiknya periksakan ke teknisi.")
        self.result_warning.setText(" ".join(warnings))
        line, state = (MASCOT_LINES["result_differ"], "worried") if differ else (
            (MASCOT_LINES["result_few"], "worried") if few else (MASCOT_LINES["result"], "happy"))
        self.result_panel.speak(line, state)
        self.result_panel.progress_text.setText("")

    def _fill_model_card(self, widgets, result, cost):
        prediction = result["prediction"]
        widgets["name"].setText(fault_label(prediction))
        widgets["top"].set_items([(fault_label(name), value) for name, value in top_predictions(result["probabilities"])])
        shown = describe_cost(cost)
        widgets["cost"].setText(shown["headline"])
        widgets["range"].setText(shown["range"])
        widgets["note"].setText(shown["note"])
        widgets["na"].setText(NOT_APPLICABLE_NOTES.get((self.session.device_type, self.profile.category, prediction), ""))

    def _fill_market_options(self):
        clear_layout(self.market_row)
        self._market_choice = None
        options = self.data.market_options(self.session.device_type, self.profile.category)
        self.market_title.setVisible(bool(options))
        for option in options:
            name = option["name"] if len(option["name"]) <= 20 else option["name"][:19] + "…"
            button = QPushButton(f"{option['label']}\n{name}\n{format_rupiah(option['price'])}")
            button.setObjectName("market")
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            button.setCheckable(True)
            button.setToolTip(option["spec"])
            button.clicked.connect(lambda checked=False, o=option: self.choose_market(o))
            self.market_group.addButton(button)
            self.market_row.addWidget(button)

    def choose_market(self, option):
        self._market_choice = option
        self.replacement.setText(str(int(option["price"])))

    def _on_price_edited(self):
        if self._market_choice and to_number(self.replacement.text()) != self._market_choice["price"]:
            self._market_choice = None
            self.market_group.setExclusive(False)
            for button in self.market_group.buttons():
                button.setChecked(False)
            self.market_group.setExclusive(True)
        self.refresh_comparison()

    def _read_inputs(self):
        def parse(text):
            number = to_number(text) if text.strip() else None
            return number, bool(text.strip()) and (number is None or number < 0)
        price, bad_price = parse(self.replacement.text())
        percent, bad_percent = parse(self.threshold.text())
        if bad_price:
            return None, None, "Harga pengganti harus berupa angka, misalnya 3500000."
        if bad_percent or (percent is not None and percent <= 0):
            return price, None, "Ambang harus berupa angka persen lebih dari 0, misalnya 50."
        return price, percent, ""

    def refresh_comparison(self):
        if not self._results:
            return
        price, percent, error = self._read_inputs()
        lines = [error] if error else []
        if price is None and not error:
            lines.append("Pilih saran perangkat di atas atau isi harga pengganti sendiri untuk melihat perbandingan.")
        elif price is not None:
            for name, title in MODEL_TITLES.items():
                cost = self._costs.get(name)
                if cost is None:
                    lines.append(f"{title}: biaya perbaikan belum tersedia.")
                    continue
                ratio = cost[2] / price if price else None
                text = f"{title}: perkiraan perbaikan {format_rupiah(cost[2])}"
                if ratio is not None:
                    text += f" = {ratio:.0%} dari harga pengganti {format_rupiah(price)}"
                    if percent is not None:
                        text += f", {'di bawah' if ratio * 100 <= percent else 'di atas'} ambangmu ({percent:g}%)"
                lines.append(text + ".")
            if percent is None:
                lines.append("Aplikasi tidak memberi saran perbaiki atau ganti kecuali kamu menetapkan ambangmu sendiri.")
        self.comparison_label.setText("\n".join(lines))
        clear_layout(self.chart_host)
        self.chart_host.addWidget(cost_chart(cost_items({n: c[2] for n, c in self._costs.items() if c}, None if error else price)))

    def save_analysis(self):
        price, percent, error = self._read_inputs()
        if error:
            self.save_status.setText("")
            self.comparison_label.setText(error)
            return
        source = "market" if self._market_choice else "manual" if price is not None else None
        name = self._market_choice["name"] if self._market_choice else None
        snapshot = build_snapshot(self.profile, self.session, self._results, self._costs, price, source, percent,
                                  self.models.version(self.session.device_type), name)
        updated = False
        try:
            if self._resume:
                updated = self.history.update(self._resume.get("id"), snapshot) is not None
            if not updated:
                self.history.add(snapshot)
        except Exception as exc:
            self.save_status.setText("")
            self.cost_notice.setText(f"Analisis belum bisa disimpan: {exc}")
            return
        self._saved = True
        self.save_button.setEnabled(False)
        self.save_status.setText("Analisis diperbarui di Log Analisis." if updated else "Tersimpan di Log Analisis.")
        self.analysis_saved.emit()

    # ---------- mulai ulang ----------
    def has_unsaved(self):
        return self.session is not None and bool(self.session.answers) and not self._saved

    def new_diagnosis(self):
        if self.has_unsaved() and not self.ask("Mulai diagnosis baru?", "Hasil dan jawaban saat ini belum disimpan. Tetap mulai ulang?",
                                                "Mulai ulang", "Batal"):
            return
        self.reset()

    def reset(self):
        self.session = self.profile = None
        self._results, self._costs, self._saved = {}, {}, False
        self._resume = self._restore_pending = None
        self.stages.setCurrentIndex(SETUP)
