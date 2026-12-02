import os
import platform
import sys
from pathlib import Path
from PySide6.QtCore import QLibraryInfo
from PySide6.QtWidgets import QApplication
from .ui import MainWindow


def choose_qt_backend():
    """Di Linux/WSL pilih wayland bila pluginnya ada, selain itu xcb. Tanpa display, hentikan dengan pesan jelas."""
    if platform.system() != "Linux" or os.environ.get("QT_QPA_PLATFORM"):
        return
    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "platforms"
    if os.environ.get("WAYLAND_DISPLAY") and list(plugins.glob("libqwayland*.so")):
        os.environ["QT_QPA_PLATFORM"] = "wayland"
    elif os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    else:
        raise RuntimeError("Tidak menemukan display desktop. Jalankan dari sesi GUI (WSLg/X11).")


def main():
    try:
        choose_qt_backend()
    except RuntimeError as exc:
        print(f"RepairCalc tidak dapat membuka GUI: {exc}", file=sys.stderr)
        return 2
    app = QApplication(sys.argv)
    app.setStyleSheet(Path(__file__).with_name("theme.qss").read_text(encoding="utf-8"))
    window = MainWindow()
    window.show()
    return app.exec()
