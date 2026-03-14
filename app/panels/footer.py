"""
footer.py — Нижній рядок головного вікна MangaUA Reader

Містить:
  - Джерело/домен поточного URL
  - Напрямок перекладу (KR → UA / EN → UA)
  - Лічильник текстових блоків (бульок)
  - Поточна сторінка / загальна кількість
  - Підказки клавіатурних скорочень
  - Індикатор стану OCR-движка (●)

Публічний API:
  set_source_domain(domain: str)
  set_lang_direction(src: str)         — 'en' або 'kr'
  set_bubble_count(count: int)
  set_page_info(current: int, total: int)
  set_ocr_status(ready: bool, message: str | None)
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QWidget,
)


# ──────────────────────────────────────────────────────────────────────────────
# Допоміжні фабрики
# ──────────────────────────────────────────────────────────────────────────────


def _sep() -> QFrame:
    """Вертикальний роздільник між секціями."""
    f = QFrame()
    f.setFrameShape(QFrame.VLine)
    f.setFixedHeight(14)
    f.setStyleSheet("color: #2e2820;")
    return f


def _label(
    text: str,
    color: str = "#7a6e58",
    mono: bool = True,
    size: int = 10,
) -> QLabel:
    lbl = QLabel(text)
    font_family = "JetBrains Mono" if mono else "Syne"
    lbl.setFont(QFont(font_family, size))
    lbl.setStyleSheet(f"color: {color}; background: transparent;")
    lbl.setTextFormat(Qt.RichText)
    return lbl


def _kbd(key: str) -> str:
    """Повертає HTML для <kbd>-стилізованого тексту клавіші."""
    return (
        f"<span style='"
        f"background:#1f1b14;"
        f"border:1px solid #2e2820;"
        f"border-radius:3px;"
        f"padding:1px 4px;"
        f"color:#7a6e58;"
        f"font-family:JetBrains Mono;"
        f"font-size:9px;"
        f"'>{key}</span>"
    )


# ──────────────────────────────────────────────────────────────────────────────
# OcrStatusIndicator — мигаючий індикатор стану OCR
# ──────────────────────────────────────────────────────────────────────────────


class OcrStatusIndicator(QWidget):
    """
    Показує стан PaddleOCR:
      ● зелений  — готовий
      ● жовтий   — ініціалізується / зайнятий
      ● червоний — помилка
    """

    _STATE_STYLES = {
        "ready":  ("#5ec890", "PaddleOCR готовий"),
        "busy":   ("#e8a020", "PaddleOCR працює…"),
        "error":  ("#c8342a", "PaddleOCR: помилка"),
        "off":    ("#3a3430", "PaddleOCR не ініціалізований"),
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "off"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        self._dot = QLabel("●")
        self._dot.setFont(QFont("Segoe UI", 9))
        self._dot.setFixedWidth(12)

        self._text = QLabel()
        self._text.setFont(QFont("JetBrains Mono", 10))

        layout.addWidget(self._dot)
        layout.addWidget(self._text)

        self.set_state("off")

    def set_state(self, state: str, custom_text: str | None = None) -> None:
        """
        state: 'ready' | 'busy' | 'error' | 'off'
        custom_text: якщо задано — замінює стандартний текст
        """
        state = state if state in self._STATE_STYLES else "off"
        self._state = state
        color, default_text = self._STATE_STYLES[state]
        text = custom_text or default_text

        self._dot.setStyleSheet(f"color: {color}; background: transparent;")
        self._text.setStyleSheet(f"color: {color}; background: transparent;")
        self._text.setText(text)


# ──────────────────────────────────────────────────────────────────────────────
# Footer — головна панель
# ──────────────────────────────────────────────────────────────────────────────


class Footer(QWidget):
    """
    Нижній рядок вікна.

    Зліва направо:
      Домен  │  Напрямок мов  │  Бульок  │  Сторінка  │  Підказки  │→│  Статус OCR
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Footer")
        self.setFixedHeight(30)
        self._build_ui()

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setStyleSheet(
            "#Footer {"
            "  background: #1c1814;"
            "  border-top: 1px solid #2e2820;"
            "}"
        )

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 0, 14, 0)
        root.setSpacing(10)

        # ── Домен ─────────────────────────────────────────────────────────────
        self._lbl_domain_key = _label("Джерело:")
        self._lbl_domain_val = _label("—", color="#b0a488")
        root.addWidget(self._lbl_domain_key)
        root.addWidget(self._lbl_domain_val)

        root.addWidget(_sep())

        # ── Мова ──────────────────────────────────────────────────────────────
        self._lbl_lang_key = _label("Мова:")
        self._lbl_lang_val = _label("KR → UA", color="#60a8e8")
        root.addWidget(self._lbl_lang_key)
        root.addWidget(self._lbl_lang_val)

        root.addWidget(_sep())

        # ── Бульок ────────────────────────────────────────────────────────────
        self._lbl_bubbles_key = _label("Бульок:")
        self._lbl_bubbles_val = _label("0", color="#b0a488")
        root.addWidget(self._lbl_bubbles_key)
        root.addWidget(self._lbl_bubbles_val)

        root.addWidget(_sep())

        # ── Сторінка ──────────────────────────────────────────────────────────
        self._lbl_page_key = _label("Стор.:")
        self._lbl_page_val = _label("—", color="#b0a488")
        root.addWidget(self._lbl_page_key)
        root.addWidget(self._lbl_page_val)

        root.addWidget(_sep())

        # ── Підказки клавіш ───────────────────────────────────────────────────
        hints_html = (
            f"{_kbd('←')} {_kbd('→')} сторінка"
            f"&nbsp;&nbsp;"
            f"{_kbd('↑')} {_kbd('↓')} булька"
            f"&nbsp;&nbsp;"
            f"{_kbd('Ctrl+L')} URL"
            f"&nbsp;&nbsp;"
            f"{_kbd('Ctrl+,')} налаш."
        )
        self._lbl_hints = _label(hints_html, color="#7a6e58", size=9)
        self._lbl_hints.setWordWrap(False)
        root.addWidget(self._lbl_hints)

        # ── Розтяжка → статус OCR справа ─────────────────────────────────────
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        root.addWidget(spacer)

        # ── OCR-статус ────────────────────────────────────────────────────────
        self._ocr_status = OcrStatusIndicator()
        root.addWidget(self._ocr_status)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def set_source_domain(self, domain: str) -> None:
        """Показує домен поточного URL. Порожній рядок → '—'."""
        self._lbl_domain_val.setText(domain.strip() or "—")

    def set_lang_direction(self, src: str) -> None:
        """
        Оновлює мітку напрямку перекладу.
        src: 'en' | 'kr'
        """
        src = src.lower()
        if src == "en":
            self._lbl_lang_val.setText("EN → UA")
            self._lbl_lang_val.setStyleSheet("color: #e8b060; background: transparent;")
        else:
            self._lbl_lang_val.setText("KR → UA")
            self._lbl_lang_val.setStyleSheet("color: #60a8e8; background: transparent;")

    def set_bubble_count(self, count: int) -> None:
        """Оновлює лічильник текстових блоків."""
        self._lbl_bubbles_val.setText(str(count))

    def set_page_info(self, current: int, total: int) -> None:
        """
        Оновлює індикатор прогресу сторінок.
        current та total: 1-based.
        """
        if total <= 0:
            self._lbl_page_val.setText("—")
        else:
            self._lbl_page_val.setText(
                f"<span style='color:#e8a020'>{current}</span>"
                f"<span style='color:#7a6e58'> / {total}</span>"
            )

    def set_ocr_status(self, state: str, message: str | None = None) -> None:
        """
        Передає стан у OcrStatusIndicator.
        state: 'ready' | 'busy' | 'error' | 'off'
        message: опціональне кастомне повідомлення
        """
        self._ocr_status.set_state(state, message)
