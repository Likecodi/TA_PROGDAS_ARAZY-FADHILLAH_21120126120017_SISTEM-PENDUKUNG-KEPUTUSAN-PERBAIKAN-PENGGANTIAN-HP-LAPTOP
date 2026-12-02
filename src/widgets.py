from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QProgressBar,
                               QScrollArea, QDialog, QComboBox, QDialogButtonBox)
try:
    import pyqtgraph as pg
except ImportError:
    pg = None
from .config import COLORS, MASCOT_LINES, ANSWER_LABELS
from .mascot import MascotWidget


def make_label(text="", name=None, wrap=True):
    label = QLabel(text)
    label.setWordWrap(wrap)
    if name:
        label.setObjectName(name)
    return label


def make_card():
    card = QFrame()
    card.setObjectName("card")
    return card


def legend_row(entries):
    colors = "&nbsp;&nbsp;&nbsp;".join(f"<span style='color:{color}'>■</span> {name}" for name, color in entries)
    return make_label(colors, "hint", wrap=False)


def bar_chart(labels, series, x_label, fmt, x_max=None, label_width=150, label_inside=False):
    """Batang horizontal. series: [(nama, warna | [warna per batang], nilai per label)]; nilai None tidak digambar."""
    values = [v for _, _, row in series for v in row if v is not None]
    if pg is None or not values:
        return make_label("Grafik belum tersedia.", "muted")
    plot = pg.PlotWidget(background=COLORS["surface"])
    plot.setFrameShape(plot.Shape.NoFrame)
    plot.setFixedHeight(56 + 32 * len(labels) * len(series))
    plot.setMouseEnabled(False, False)
    plot.setMenuEnabled(False)
    plot.hideButtons()
    plot.invertY(True)
    limit = x_max or max(values) * 1.3
    plot.setXRange(0, limit, padding=0)
    plot.setYRange(-0.5, len(labels) - 0.5, padding=0)
    plot.setLabel("bottom", x_label)
    left, bottom = plot.getAxis("left"), plot.getAxis("bottom")
    left.setTicks([[(i, name) for i, name in enumerate(labels)]])
    left.setWidth(label_width)
    bottom.enableAutoSIPrefix(False)
    for axis in (left, bottom):
        axis.setPen(COLORS["border"])
        axis.setTextPen(COLORS["muted"])
    height = 0.7 / len(series)
    for index, (_, color, row) in enumerate(series):
        offset = (index - (len(series) - 1) / 2) * height
        shown = [(i, v) for i, v in enumerate(row) if v is not None]
        brushes = [color[i] if isinstance(color, list) else color for i, _ in shown]
        plot.addItem(pg.BarGraphItem(x0=0, y=[i + offset for i, _ in shown], height=height * 0.85,
                                     width=[v for _, v in shown], brushes=brushes, pen=pg.mkPen(None)))
        for i, v in shown:
            text = pg.TextItem(fmt(v), color=COLORS["text"], anchor=(1, 0.5) if label_inside else (0, 0.5))
            text.setPos(v - limit * 0.015 if label_inside else v + limit * 0.01, i + offset)
            plot.addItem(text)
    return plot


class ProbabilityList(QWidget):
    """Tiga kemungkinan teratas model sebagai batang tipis."""

    def __init__(self, model_name, rows=3):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.rows = []
        for _ in range(rows):
            name, percent = make_label(wrap=False), make_label(wrap=False)
            percent.setAlignment(Qt.AlignmentFlag.AlignRight)
            bar = QProgressBar()
            bar.setObjectName("prob")
            bar.setProperty("model", model_name)
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            top = QHBoxLayout()
            top.addWidget(name, 1)
            top.addWidget(percent)
            layout.addLayout(top)
            layout.addWidget(bar)
            self.rows.append((name, percent, bar))

    def set_items(self, items):
        for row, item in zip(self.rows, items + [None] * len(self.rows)):
            for widget in row:
                widget.setVisible(item is not None)
            if item:
                label, value = item
                row[0].setText(label)
                row[1].setText(f"{value:.0%}")
                row[2].setValue(round(value * 1000))


class MascotPanel(QWidget):
    NARROW = 240

    def __init__(self, text=MASCOT_LINES["start"]):
        super().__init__()
        self.setMinimumWidth(280)
        layout = QVBoxLayout(self)
        self.bubble = QFrame()
        self.bubble.setObjectName("bubble")
        QVBoxLayout(self.bubble).addWidget(make_label(text))
        self.say = self.bubble.findChild(QLabel)
        self.mascot = MascotWidget()
        self.progress_text = make_label("", "muted")
        self.progress_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.bubble)
        layout.addWidget(self.mascot, 1)
        layout.addWidget(self.progress_text)

    def speak(self, text, state=None):
        self.say.setText(text)
        if state:
            self.mascot.set_state(state)

    def resizeEvent(self, event):
        self.bubble.setVisible(self.width() >= self.NARROW)
        super().resizeEvent(event)


class ReviewDialog(QDialog):
    def __init__(self, rows, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tinjau jawaban")
        self.setMinimumSize(640, 480)
        outer = QVBoxLayout(self)
        outer.addWidget(make_label("Ubah jawaban yang ingin dikoreksi, lalu tekan Simpan perubahan.", "muted"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        grid = QGridLayout(body)
        self.combos = {}
        for row, item in enumerate(rows):
            grid.addWidget(make_label(f"{row + 1}. {item['question']}"), row, 0)
            combo = QComboBox()
            for value, label in ANSWER_LABELS.items():
                combo.addItem(label, value)
            combo.setCurrentIndex(combo.findData(item["answer"]))
            grid.addWidget(combo, row, 1)
            self.combos[item["feature"]] = (combo, item["answer"])
        grid.setColumnStretch(0, 1)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        buttons = QDialogButtonBox()
        buttons.addButton("Simpan perubahan", QDialogButtonBox.ButtonRole.AcceptRole).setObjectName("primary")
        buttons.addButton("Batal", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def changes(self):
        return {feature: combo.currentData() for feature, (combo, old) in self.combos.items()
                if combo.currentData() != old}
