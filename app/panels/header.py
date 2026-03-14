"""
header.py — Верхній рядок головного вікна MangaUA Reader

Містить:
  - Логотип (MangaUA)
  - URL-рядок з кнопкою вибору локальної папки
  - Lang-toggle (EN / KR)
  - Кнопку «Завантажити»
  - Кнопку налаштувань (⚙)

Сигнали:
  url_submitted(str)       — користувач натиснув «Завантажити» або Enter
  folder_selected(str)     — вибрано локальну папку через QFileDialog
  lang_changed(str)        — мова змінена ('en' або 'kr')
  settings_requested()     — натиснута кнопка ⚙
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from app.widgets.url_line_edit import UrlLineEdit


# ──────────────────────────────────────────────────────────────────────────────
# Спільні утиліти: Масштабування
# ──────────────────────────────────────────────────────────────────────────────

class _Scale:
    _ratio: float = 1.0
    _initialized: bool = False

    @classmethod
    def init(cls) -> None:
        if cls._initialized:
            return
        screen = QApplication.primaryScreen()
        if screen:
            dpi = screen.logicalDotsPerInch()
            cls._ratio = max(0.75, min(dpi / 96.0, 3.0))
        cls._initialized = True

    @classmethod
    def px(cls, base: int) -> int:
        return max(1, round(base * cls._ratio))

    @classmethod
    def pt(cls, base: float) -> float:
        return base * cls._ratio


# ──────────────────────────────────────────────────────────────────────────────
# LangToggle — перемикач мови джерела (EN / KR)
# ──────────────────────────────────────────────────────────────────────────────


class LangToggle(QWidget):
    """Два кнопки EN / KR у вигляді сегментованого Toggle."""

    lang_changed = Signal(str)  # 'en' або 'kr'

    _LANGS = [
        ("EN", "en", "#e8b06022", "#e8b060", "#e8b06033"),
        ("KR", "kr", "#60a8e822", "#60a8e8", "#60a8e833"),
    ]

    def __init__(self, default: str = "kr", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current = default
        self._buttons: dict[str, QPushButton] = {}
        self._build_ui()
        self._apply_state()

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        frame = QFrame()
        frame.setObjectName("LangToggleFrame")
        frame.setStyleSheet(
            "#LangToggleFrame {"
            "  background: #252018;"
            "  border: 1px solid #2e2820;"
            "  border-radius: 6px;"
            "}"
        )
        frame_layout = QHBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)

        for label, lang, bg_on, fg_on, border_on in self._LANGS:
            btn = QPushButton(label)
            btn.setObjectName(f"LangBtn_{lang}")
            btn.setCursor(Qt.PointingHandCursor)
            
            _Scale.init()
            h = _Scale.px(32)
            btn.setFixedHeight(h)
            btn.setMinimumWidth(max(_Scale.px(44), h))
            btn.setFont(QFont("Syne", int(_Scale.pt(11)), QFont.Bold))
            btn.setFlat(True)
            btn.clicked.connect(lambda _, l=lang: self._on_click(l))
            
            # зберігаємо CSS-дані для стилізації
            btn.setProperty("lang", lang)
            btn.setProperty("bg_on", bg_on)
            btn.setProperty("fg_on", fg_on)
            btn.setProperty("border_on", border_on)

            frame_layout.addWidget(btn)
            self._buttons[lang] = btn

        layout.addWidget(frame)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def _apply_state(self) -> None:
        for lang, btn in self._buttons.items():
            if lang == self._current:
                bg = btn.property("bg_on")
                fg = btn.property("fg_on")
                br = btn.property("border_on")
                btn.setStyleSheet(
                    f"QPushButton {{"
                    f"  background: {bg};"
                    f"  color: {fg};"
                    f"  border: 1px solid {br};"
                    f"  border-radius: 5px;"
                    f"  padding: 0 14px;"
                    f"  letter-spacing: 1px;"
                    f"}}"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton {"
                    "  background: transparent;"
                    "  color: #7a6e58;"
                    "  border: none;"
                    "  padding: 0 14px;"
                    "  letter-spacing: 1px;"
                    "}"
                    "QPushButton:hover { color: #b0a488; }"
                )

    # ── Слоти ─────────────────────────────────────────────────────────────────

    def _on_click(self, lang: str) -> None:
        if lang == self._current:
            return
        self._current = lang
        self._apply_state()
        self.lang_changed.emit(lang)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def current_lang(self) -> str:
        return self._current

    def set_lang(self, lang: str) -> None:
        if lang in self._buttons and lang != self._current:
            self._current = lang
            self._apply_state()


# ──────────────────────────────────────────────────────────────────────────────
# Header — головна панель
# ──────────────────────────────────────────────────────────────────────────────


class Header(QWidget):
    """
    Верхня панель вікна.

    Сигнали
    -------
    url_submitted(str)
        Емітується при натисканні «Завантажити» або Enter у полі URL.
    lang_changed(str)
        'en' або 'kr' — при зміні мови OCR.
    settings_requested()
        При натисканні кнопки ⚙.
    """

    url_submitted = Signal(str)
    lang_changed = Signal(str)
    settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Header")
        _Scale.init()
        self.setFixedHeight(_Scale.px(52))
        self._build_ui()
        self._connect_signals()
        self._setup_shortcuts()

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setStyleSheet(
            "#Header {"
            "  background: #1c1814;"
            "  border-bottom: 1px solid #2e2820;"
            "}"
        )

        root = QHBoxLayout(self)
        root.setContentsMargins(_Scale.px(12), 0, _Scale.px(12), 0)
        root.setSpacing(_Scale.px(10))

        # ── Логотип ───────────────────────────────────────────────────────────
        self.logo = QLabel("Manga<span style='color:#e8a020'>UA</span>")
        self.logo.setObjectName("Logo")
        self.logo.setTextFormat(Qt.RichText)
        self.logo.setFont(QFont("Syne", int(_Scale.pt(16)), QFont.ExtraBold))
        self.logo.setStyleSheet("color: #f0ead8; letter-spacing: -0.5px;")
        
        # Щоб логотип не сплющувався і не міняв розмір
        self.logo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self.logo.setFixedWidth(_Scale.px(104))
        root.addWidget(self.logo)

        # ── URL-рядок ─────────────────────────────────────────────────────────
        self.url_edit = UrlLineEdit(
            placeholder="https://manhwaclan.com/manga/solo-leveling/chapter-1/",
            parent=self,
        )
        self.url_edit.setSizePolicy(QSizePolicy.MinimumExpanding, QSizePolicy.Fixed)
        root.addWidget(self.url_edit, stretch=1)



        # ── Lang Toggle ───────────────────────────────────────────────────────
        self.lang_toggle = LangToggle(default="kr")
        root.addWidget(self.lang_toggle)

        # ── Роздільник ────────────────────────────────────────────────────────
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("color: #2e2820;")
        sep.setFixedHeight(_Scale.px(28))
        root.addWidget(sep)

        # ── Кнопка «Завантажити» ─────────────────────────────────────────────
        self.btn_load = QPushButton("Завантажити")
        self.btn_load.setObjectName("BtnLoad")
        self.btn_load.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_load.setCursor(Qt.PointingHandCursor)
        self.btn_load.setFixedHeight(_Scale.px(34))
        self.btn_load.setMinimumWidth(_Scale.px(140))
        self.btn_load.setFont(QFont("Syne", int(_Scale.pt(11)), QFont.Bold))
        self.btn_load.setStyleSheet(
            "#BtnLoad {"
            "  background: #e8a020;"
            "  color: #0f0e0d;"
            "  border: none;"
            "  border-radius: 7px;"
            "  padding: 0 18px;"
            "  letter-spacing: 0.3px;"
            "}"
            "#BtnLoad:hover  { background: #f0b030; }"
            "#BtnLoad:pressed { background: #d09010; }"
            "#BtnLoad:disabled {"
            "  background: #2e2820;"
            "  color: #5a5040;"
            "}"
        )
        root.addWidget(self.btn_load)

        # ── Кнопка «Налаштування» ────────────────────────────────────────────
        self.btn_settings = QPushButton("Налаштування")
        self.btn_settings.setObjectName("BtnSettings")
        self.btn_settings.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_settings.setCursor(Qt.PointingHandCursor)
        self.btn_settings.setFixedHeight(_Scale.px(34))
        self.btn_settings.setFont(QFont("Syne", int(_Scale.pt(11)), QFont.Bold))
        self.btn_settings.setStyleSheet(
            "#BtnSettings {"
            "  background: #1f1b14;"
            "  color: #7a6e58;"
            "  border: 1px solid #2e2820;"
            "  border-radius: 7px;"
            "  padding: 0 16px;"
            "  letter-spacing: 0.3px;"
            "}"
            "#BtnSettings:hover  { background: #252018; color: #b0a488; border-color: #8a5e10; }"
            "#BtnSettings:pressed { background: #1a1510; }"
        )
        root.addWidget(self.btn_settings)

    # ── З'єднання сигналів ───────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        self.btn_load.clicked.connect(self._on_load_clicked)
        self.btn_settings.clicked.connect(self.settings_requested)
        self.url_edit.returnPressed.connect(self._on_load_clicked)
        self.lang_toggle.lang_changed.connect(self.lang_changed)

    def _setup_shortcuts(self) -> None:
        # Ctrl+L — фокус на URL-рядок
        sc = QShortcut(QKeySequence("Ctrl+L"), self)
        sc.activated.connect(lambda: (self.url_edit.setFocus(), self.url_edit.selectAll()))

    # ── Слоти ─────────────────────────────────────────────────────────────────

    def _on_load_clicked(self) -> None:
        url = self.url_edit.text().strip()
        if url:
            self.url_submitted.emit(url)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def set_loading(self, loading: bool) -> None:
        """Блокує/розблоковує кнопку «Завантажити» під час завантаження."""
        self.btn_load.setEnabled(not loading)
        self.btn_load.setText("⏳ Завантаження…" if loading else "Завантажити")

    def current_url(self) -> str:
        return self.url_edit.text().strip()

    def current_lang(self) -> str:
        return self.lang_toggle.current_lang()

    def set_url(self, url: str) -> None:
        self.url_edit.setText(url)
