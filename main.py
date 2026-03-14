"""
main.py — Точка входу MangaUA Reader

Відповідальності:
  1. Ініціалізувати QApplication з правильними атрибутами
  2. Завантажити глобальну QSS тему
  3. Встановити шрифти з Google Fonts (за наявності) або системні fallback
  4. Відкрити MainWindow
  5. Запустити event-loop
"""

from __future__ import annotations

import sys
from pathlib import Path
from PySide6.QtGui import QFontDatabase
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from app.main_window import MainWindow


def _app_root() -> Path:
    """Абсолютний шлях до кореня проекту (поруч із цим файлом)."""
    return Path(__file__).resolve().parent


def _load_theme(app) -> None:
    """Читає app/styles/theme.qss і встановлює як глобальний stylesheet."""
    qss_path = _app_root() / "app" / "styles" / "theme.qss"
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))
    else:
        print(f"[WARN] theme.qss not found at {qss_path}", file=sys.stderr)


def _setup_fonts() -> None:
    """
    Завантажує необхідні шрифти.

    Порядок спроб:
      1. Вбудовані ресурси Qt (якщо є .qrc)
      2. Системні шрифти (JetBrains Mono, Syne, Literata, Noto Sans KR)
         — якщо не встановлені, Qt підбере найближчий замінник автоматично.
    """
    

    # Шукаємо .ttf / .otf у папці app/styles/fonts/ (опційно)
    fonts_dir = _app_root() / "app" / "styles" / "fonts"
    if fonts_dir.exists():
        for font_file in fonts_dir.glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(font_file))
        for font_file in fonts_dir.glob("*.otf"):
            QFontDatabase.addApplicationFont(str(font_file))


def main() -> int:
    # ── 1. High-DPI перед QApplication ────────────────────────────────────────
    

    # Qt6: High-DPI включений за замовчуванням; залишаємо явно для ясності
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("MangaUA Reader")
    app.setOrganizationName("MangaUA")
    app.setApplicationVersion("0.1.0")

    # ── 2. Шрифти ─────────────────────────────────────────────────────────────
    _setup_fonts()

    # ── 3. Тема ───────────────────────────────────────────────────────────────
    _load_theme(app)

    # ── 4. MainWindow ─────────────────────────────────────────────────────────
    

    window = MainWindow()
    window.show()

    # ── 5. Event loop ─────────────────────────────────────────────────────────
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
