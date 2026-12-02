import math
from PySide6.QtCore import QRectF, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget
from .config import MASCOT_DIR, MASCOT_STATES

ASPECT = 3 / 4


class MascotWidget(QWidget):
    """Maskot dari assets/mascot/<state>.svg (rasio 3:4), selalu dimuat utuh di tengah widget."""

    def __init__(self, parent=None, asset_dir=MASCOT_DIR):
        super().__init__(parent)
        self.state = "idle"
        self._phase = 0.0
        self._renderers = {}
        for state in MASCOT_STATES:
            path = asset_dir / f"{state}.svg"
            renderer = QSvgRenderer(str(path)) if path.is_file() else None
            self._renderers[state] = renderer if renderer is not None and renderer.isValid() else None
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        self.setMinimumSize(150, 200)

    def set_state(self, state):
        if state not in MASCOT_STATES:
            raise ValueError(f"State maskot tidak dikenal: {state}")
        self.state = state
        self.update()

    def uses_svg(self, state=None):
        return self._renderers[state or self.state] is not None

    def showEvent(self, event):
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        self._phase += 0.12
        if self.state in ("idle", "thinking"):
            self.update()

    def portrait_rect(self):
        width = min(self.width(), self.height() * ASPECT)
        height = width / ASPECT
        return QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)

    def paintEvent(self, event):
        renderer = self._renderers[self.state]
        if renderer is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.portrait_rect()
        painter.translate(rect.center())
        if self.state == "idle":
            scale = 1 + 0.015 * math.sin(self._phase)
            painter.scale(scale, scale)
        elif self.state == "thinking":
            painter.translate(1.5 * math.sin(self._phase * 5), 0)
        painter.translate(-rect.center())
        renderer.render(painter, rect)
        painter.end()
