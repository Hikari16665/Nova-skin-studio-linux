# SPDX-License-Identifier: GPL-3.0-only
import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator, QTimer
from PySide6.QtGui import QFont, QIcon, QPalette, QColor
from PySide6.QtWidgets import QApplication

from studio.editor import Editor


def application():
    app = QApplication(["nova-skin-studio"])
    app.setApplicationName("星语皮肤工坊")
    app.setDesktopFileName("nova-skin-studio")
    app.setStyle("Fusion")
    palette = app.style().standardPalette()
    for role, color in (("Base", "#ffffff"), ("Window", "#ffffff"), ("Text", "#223146"),
                        ("WindowText", "#223146"), ("Button", "#ffffff"), ("ButtonText", "#223146"),
                        ("Highlight", "#087764"), ("HighlightedText", "#ffffff")):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(palette)
    app.setFont(QFont("Noto Sans CJK SC", 10))
    base = Path(__file__).resolve().parent
    icon = base / "studio.svg"
    app.setWindowIcon(QIcon(str(icon if icon.exists() else base.parent / "windows/icons/studio.svg")))
    app.setStyleSheet((base / "studio/style.qss").read_text(encoding="utf-8").replace("STUDIO_PATH", str(base / "studio")))
    app.translator = QTranslator(app)
    if app.translator.load(QLocale("zh_CN"), "qtbase", "_",
                           QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(app.translator)
    return app


def main():
    parser = argparse.ArgumentParser(prog="nova-skin-studio", description="星语皮肤工坊 · Linux x86_64")
    parser.add_argument("file", nargs="?", type=Path, help=".novaplugin、.novaskin、design.json 或 theme.json")
    parser.add_argument("--version", action="version", version="%(prog)s 1.0.6.3-beta.14.1 (Linux x86_64)")
    args = parser.parse_args()
    app = application()
    editor = Editor()
    editor.show()
    if args.file:
        QTimer.singleShot(0, lambda: editor.open(args.file))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
