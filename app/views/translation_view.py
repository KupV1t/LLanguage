"""
translation_view.py — Бічна панель оригінального тексту та перекладу

Структура (зверху донизу):
  ┌─────────────────────────────────────┐
  │  RPHeader  (заголовок + OCR badge)  │
  ├─────────────────────────────────────│
  │  FilterBar (чіпи фільтрів)          │
  ├─────────────────────────────────────│
  │  PairsScrollArea                    │
  │    └─ list of TextPairCard          │
  ├─────────────────────────────────────│
  │  VocabSection  (словник сторінки)   │
  └─────────────────────────────────────┘

Масштабування:
  Всі відступи, розміри шрифтів та ширини зберігаються у _Scale
  і обчислюються один раз через логічний DPI поточного екрана.
  Це дає коректний вигляд на дисплеях від 96 dpi (1080p) до 192 dpi (4K HiDPI).

Публічний API TranslationView:
  populate(blocks: list[TextBlock])      — заповнити картки (замінює поточні)
  append_block(block: TextBlock)         — додати одну картку (streaming)
  clear()                                — очистити всі картки і словник
  highlight_card(index: int)             — прокрутити до картки та підсвітити
  set_ocr_state(state: str, msg: str)    — оновити OCR badge ('ready'|'busy'|'error'|'off')
  set_filter(kind: str)                  — встановити фільтр програмно

Сигнали:
  card_clicked(index: int)              — картка клікнута (для зв'язку з reader_view)
  vocab_word_clicked(src: str, ua: str) — слово зі словника клікнуто
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import (
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QAbstractScrollArea,
    QPushButton,
)


# ──────────────────────────────────────────────────────────────────────────────
# Дані
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class TextBlock:
    """Один текстовий блок (розпізнаний бульбашка/монолог/SFX)."""

    index: int                    # 0-based порядковий номер на сторінці
    lang: str                     # 'en' або 'kr'
    kind: str                     # 'dialog' | 'monologue' | 'sfx' | 'system'
    panel_label: str              # 'A', 'B', 'C'… або 'top-left' тощо
    original: str                 # текст OCR
    translated: str               # перекладений текст (може бути порожнім)
    confidence: float             # 0.0 – 1.0 (впевненість OCR)
    bbox: tuple[int, int, int, int] = field(default_factory=lambda: (0, 0, 0, 0))
    vocab: list[tuple[str, str]] = field(default_factory=list)  # [(src, ua), ...]


# ──────────────────────────────────────────────────────────────────────────────
# DPI-aware Scale helper
# ──────────────────────────────────────────────────────────────────────────────

class _Scale:
    """
    Зберігає масштабні коефіцієнти відносно базового DPI = 96.
    Викликається один раз при першому відображенні вікна.
    """

    _ratio: float = 1.0
    _initialized: bool = False

    @classmethod
    def init(cls) -> None:
        if cls._initialized:
            return
        screen = QApplication.primaryScreen()
        if screen:
            logical_dpi = screen.logicalDotsPerInch()
            cls._ratio = max(0.75, min(logical_dpi / 96.0, 3.0))
        cls._initialized = True

    @classmethod
    def px(cls, base: int) -> int:
        """Конвертує базовий піксель (при 96 dpi) у масштабований."""
        return max(1, round(base * cls._ratio))

    @classmethod
    def pt(cls, base: float) -> float:
        """Конвертує базовий розмір шрифту у масштабований."""
        return base * cls._ratio

    @classmethod
    def ratio(cls) -> float:
        return cls._ratio


# ──────────────────────────────────────────────────────────────────────────────
# Кольори (центральна таблиця — змінюється в одному місці)
# ──────────────────────────────────────────────────────────────────────────────

class C:
    PANEL_BG    = "#17140f"
    WARM_DARK   = "#1c1814"
    CARD_BG     = "#1f1b14"
    CARD_2      = "#252018"
    BORDER      = "#2e2820"
    AMBER       = "#e8a020"
    AMBER_DIM   = "#8a5e10"
    RED         = "#c8342a"
    GREEN       = "#28885a"
    GREEN_BRIGHT= "#5ec890"
    TXT_MAIN    = "#f0ead8"
    TXT_DIM     = "#7a6e58"
    TXT_MID     = "#b0a488"
    SRC_EN      = "#e8b060"
    SRC_KR      = "#60a8e8"
    UA          = "#5ec890"
    AMBER_A22   = "#e8a02022"
    BORDER_A44  = "#2e282044"


# ──────────────────────────────────────────────────────────────────────────────
# Утиліти
# ──────────────────────────────────────────────────────────────────────────────

def _font(family: str, size_pt: float, weight: int = QFont.Normal) -> QFont:
    f = QFont(family, math.ceil(_Scale.pt(size_pt)))
    f.setWeight(weight)
    return f


def _label(text: str = "", color: str = C.TXT_MAIN, mono: bool = False,
           size: float = 11.0, bold: bool = False, rich: bool = False) -> QLabel:
    lbl = QLabel(text)
    family = "JetBrains Mono" if mono else "Literata"
    lbl.setFont(_font(family, size, QFont.Bold if bold else QFont.Normal))
    lbl.setStyleSheet(f"color: {color}; background: transparent;")
    if rich:
        lbl.setTextFormat(Qt.RichText)
    lbl.setWordWrap(True)
    return lbl


def _hline() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {C.BORDER}; border: none;")
    return f


def _vline() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.VLine)
    f.setFixedWidth(1)
    f.setStyleSheet(f"background: {C.BORDER}; border: none;")
    return f


# ──────────────────────────────────────────────────────────────────────────────
# ConfidenceBar — мінімальна смужка впевненості OCR
# ──────────────────────────────────────────────────────────────────────────────

class ConfidenceBar(QWidget):
    """
    Горизонтальна міні-смужка 0–100% + цифра.
    Колір:  ≥90% зелений,  70–90% бурштиновий,  <70% червоний.
    """

    def __init__(self, value: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = max(0.0, min(value, 1.0))
        self._build()

    def _build(self) -> None:
        _Scale.init()
        w_bar = _Scale.px(38)
        h_bar = _Scale.px(3)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_Scale.px(5))

        # track
        track = QFrame()
        track.setFixedSize(w_bar, h_bar)
        track.setStyleSheet(f"background: {C.BORDER}; border-radius: {h_bar // 2}px;")

        # fill
        fill_color = (
            C.GREEN_BRIGHT if self._value >= 0.90
            else C.AMBER if self._value >= 0.70
            else C.RED
        )
        fill = QFrame(track)
        fill.setFixedSize(max(2, round(w_bar * self._value)), h_bar)
        fill.setStyleSheet(f"background: {fill_color}; border-radius: {h_bar // 2}px;")
        fill.move(0, 0)

        layout.addWidget(track)

        pct = round(self._value * 100)
        pct_color = (
            C.GREEN_BRIGHT if self._value >= 0.90
            else C.AMBER if self._value >= 0.70
            else C.RED
        )
        num_lbl = _label(f"{pct}%", color=pct_color, mono=True, size=8.5)
        num_lbl.setFixedWidth(_Scale.px(28))
        layout.addWidget(num_lbl)

        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


# ──────────────────────────────────────────────────────────────────────────────
# KindBadge — тип блоку (діалог / монолог / SFX / системний)
# ──────────────────────────────────────────────────────────────────────────────

_KIND_META: dict[str, tuple[str, str, str]] = {
    #  kind        label        fg         bg
    "dialog":    ("діалог",   "#e8b060", "#e8b06018"),
    "monologue": ("монолог",  "#60a8e8", "#60a8e818"),
    "sfx":       ("SFX",      "#c890e8", "#c890e818"),
    "system":    ("система",  "#5ec890", "#5ec89018"),
}
_KIND_DEFAULT = ("?",    C.TXT_DIM, C.CARD_2)


class KindBadge(QLabel):
    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        meta = _KIND_META.get(kind)
        if meta:
            label, fg, bg = meta
        else:
            label, fg, bg = _KIND_DEFAULT

        self.setText(label)
        self.setFont(_font("Syne", 9.0, QFont.Bold))
        pad_h = _Scale.px(7)
        pad_v = _Scale.px(2)
        radius = _Scale.px(3)
        self.setStyleSheet(
            f"color: {fg};"
            f"background: {bg};"
            f"border: 1px solid {fg}33;"
            f"border-radius: {radius}px;"
            f"padding: {pad_v}px {pad_h}px;"
        )
        self.setAlignment(Qt.AlignCenter)


# ──────────────────────────────────────────────────────────────────────────────
# LangBadge — мовний значок (EN / KR)
# ──────────────────────────────────────────────────────────────────────────────

class LangBadge(QLabel):
    _STYLES = {
        "en": (C.SRC_EN, "#e8b06018", "#e8b06033"),
        "kr": (C.SRC_KR, "#60a8e818", "#60a8e833"),
    }

    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        fg, bg, border = self._STYLES.get(lang.lower(), (C.TXT_DIM, C.CARD_2, C.BORDER))
        self.setText(lang.upper())
        self.setFont(_font("Syne", 9.5, QFont.Bold))
        pad_h = _Scale.px(7)
        pad_v = _Scale.px(2)
        radius = _Scale.px(3)
        self.setStyleSheet(
            f"color: {fg};"
            f"background: {bg};"
            f"border: 1px solid {border};"
            f"border-radius: {radius}px;"
            f"padding: {pad_v}px {pad_h}px;"
            "letter-spacing: 0.8px;"
        )
        self.setAlignment(Qt.AlignCenter)


# ──────────────────────────────────────────────────────────────────────────────
# DividerArrow — роздільник ↓ між оригіналом та перекладом
# ──────────────────────────────────────────────────────────────────────────────

class DividerArrow(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        h = _Scale.px(18)
        self.setFixedHeight(h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(_Scale.px(4), 0, _Scale.px(4), 0)
        layout.setSpacing(_Scale.px(6))

        left = QFrame()
        left.setFrameShape(QFrame.HLine)
        left.setStyleSheet(f"background: {C.BORDER}; border: none;")
        left.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        left.setFixedHeight(1)

        arrow = _label("↓", color=C.TXT_DIM, mono=False, size=9.0)
        arrow.setAlignment(Qt.AlignCenter)
        arrow.setWordWrap(False)

        right = QFrame()
        right.setFrameShape(QFrame.HLine)
        right.setStyleSheet(f"background: {C.BORDER}; border: none;")
        right.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        right.setFixedHeight(1)

        layout.addWidget(left)
        layout.addWidget(arrow)
        layout.addWidget(right)


# ──────────────────────────────────────────────────────────────────────────────
# TextRow — один рядок (оригінал або переклад) з індикатором-рискою
# ──────────────────────────────────────────────────────────────────────────────

class TextRow(QWidget):
    """
    ┌─ ▐ ── label ──────────────────┐
    │      text …                   │
    └───────────────────────────────┘
    """

    def __init__(
        self,
        label_text: str,
        body_text: str,
        indicator_color: str,
        lang: str = "uk",           # 'en' | 'kr' | 'uk'
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        _Scale.init()
        self._build(label_text, body_text, indicator_color, lang)

    def _build(
        self, label_text: str, body_text: str,
        ind_color: str, lang: str
    ) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(_Scale.px(9))

        # Кольорова вертикальна риска
        ind = QFrame()
        ind.setFixedWidth(_Scale.px(3))
        ind.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        ind.setStyleSheet(
            f"background: {ind_color}88;"
            f"border-radius: {_Scale.px(2)}px;"
        )
        root.addWidget(ind)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, _Scale.px(2), 0, _Scale.px(2))
        body_layout.setSpacing(_Scale.px(3))

        # Мітка
        lbl = _label(label_text, color=C.TXT_DIM, mono=True, size=8.5)
        lbl.setWordWrap(False)
        body_layout.addWidget(lbl)

        # Текст
        font_family = (
            "Noto Sans KR" if lang == "kr"
            else "Literata"
        )
        txt = QLabel(body_text)
        txt.setFont(_font(font_family, 12.0 if lang == "kr" else 13.0))
        txt.setWordWrap(True)
        txt.setTextInteractionFlags(Qt.TextSelectableByMouse)
        italic = lang in ("en",)
        style = (
            f"color: {C.TXT_MID};"
            f"background: transparent;"
            + ("font-style: italic;" if italic else "")
        )
        txt.setStyleSheet(style)
        body_layout.addWidget(txt)

        root.addWidget(body, stretch=1)

        # публічне посилання для оновлення
        self.text_label = txt

    def update_text(self, text: str) -> None:
        self.text_label.setText(text)


# ──────────────────────────────────────────────────────────────────────────────
# CardHeader — шапка картки (#N, мова, панель, тип, впевненість, кнопки)
# ──────────────────────────────────────────────────────────────────────────────

class CardHeader(QWidget):
    copy_clicked = Signal()
    bookmark_clicked = Signal()

    def __init__(self, block: "TextBlock", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self._build(block)

    def _build(self, b: "TextBlock") -> None:
        self.setFixedHeight(_Scale.px(32))
        self.setStyleSheet(f"background: {C.CARD_2};")

        root = QHBoxLayout(self)
        root.setContentsMargins(_Scale.px(10), 0, _Scale.px(10), 0)
        root.setSpacing(_Scale.px(7))

        # #N
        n_lbl = _label(f"#{b.index + 1}", color=C.TXT_DIM, mono=True, size=9.5, bold=True)
        n_lbl.setFixedWidth(_Scale.px(22))
        root.addWidget(n_lbl)

        # Мова
        root.addWidget(LangBadge(b.lang))

        # Тип (dialog / sfx …)
        root.addWidget(KindBadge(b.kind))

        # Панель
        if b.panel_label:
            panel_lbl = _label(
                f"Пан. {b.panel_label}", color=C.TXT_DIM, mono=True, size=8.5
            )
            panel_lbl.setWordWrap(False)
            root.addWidget(panel_lbl)

        root.addStretch(1)

        # Впевненість OCR
        root.addWidget(ConfidenceBar(b.confidence))

        # Кнопка копіювати
        self._btn_copy = self._icon_btn("⎘", "Копіювати оригінал")
        self._btn_copy.clicked.connect(self.copy_clicked)
        root.addWidget(self._btn_copy)

        # Кнопка закладка
        self._btn_bm = self._icon_btn("🔖", "Додати в збережені")
        self._btn_bm.clicked.connect(self.bookmark_clicked)
        root.addWidget(self._btn_bm)

    @staticmethod
    def _icon_btn(icon: str, tooltip: str) -> QPushButton:
        btn = QPushButton(icon)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.PointingHandCursor)
        sz = _Scale.px(22)
        btn.setFixedSize(sz, sz)
        btn.setFont(_font("Segoe UI Emoji", 10.0))
        btn.setStyleSheet(
            "QPushButton {"
            f"  background: transparent; color: {C.TXT_DIM};"
            "  border: none; border-radius: 4px;"
            "}"
            f"QPushButton:hover {{ color: {C.TXT_MAIN}; background: #ffffff0f; }}"
        )
        return btn


# ──────────────────────────────────────────────────────────────────────────────
# TranslationSection — переклад (UA) + кнопка "Перекласти"
# ──────────────────────────────────────────────────────────────────────────────

class TranslationSection(QWidget):
    translate_requested = Signal()

    def __init__(
        self, translated: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        _Scale.init()
        self._build(translated)

    def _build(self, translated: str) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        if translated:
            self._row = TextRow(
                "українська",
                translated,
                indicator_color=C.UA,
                lang="uk",
            )
            root.addWidget(self._row)
        else:
            # Показуємо кнопку "Перекласти"
            placeholder_w = QWidget()
            ph_layout = QHBoxLayout(placeholder_w)
            ph_layout.setContentsMargins(_Scale.px(12), _Scale.px(6), _Scale.px(12), _Scale.px(6))

            ind = QFrame()
            ind.setFixedWidth(_Scale.px(3))
            ind.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            ind.setStyleSheet(
                f"background: {C.UA}44; border-radius: {_Scale.px(2)}px;"
            )
            ph_layout.addWidget(ind)
            ph_layout.addSpacing(_Scale.px(9))

            btn = QPushButton("⟳  Перекласти")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFont(_font("Syne", 10.0, QFont.Bold))
            btn.setFixedHeight(_Scale.px(26))
            btn.setStyleSheet(
                "QPushButton {"
                f"  background: {C.UA}18;"
                f"  color: {C.UA};"
                f"  border: 1px solid {C.UA}44;"
                f"  border-radius: {_Scale.px(5)}px;"
                "  padding: 0 12px;"
                "}"
                f"QPushButton:hover {{ background: {C.UA}28; }}"
            )
            btn.clicked.connect(self.translate_requested)
            ph_layout.addWidget(btn)
            ph_layout.addStretch(1)

            root.addWidget(placeholder_w)
            self._row = None  # type: ignore[assignment]

    def set_translation(self, text: str) -> None:
        """Оновити переклад після отримання від API."""
        if self._row:
            self._row.update_text(text)


# ──────────────────────────────────────────────────────────────────────────────
# TextPairCard — повна картка одного текстового блоку
# ──────────────────────────────────────────────────────────────────────────────

class TextPairCard(QWidget):
    """
    Повна картка одного бульбашки/монологу/SFX.
    Клік на картку → card_selected(index).
    """

    card_selected = Signal(int)   # index блоку
    copy_triggered = Signal(int)
    translate_triggered = Signal(int)

    _ACTIVE_STYLE = (
        f"background: {C.CARD_BG};"
        f"border: 1px solid {C.AMBER};"
        f"border-radius: {{r}}px;"
    )
    _IDLE_STYLE = (
        f"background: {C.CARD_BG};"
        f"border: 1px solid {C.BORDER};"
        f"border-radius: {{r}}px;"
    )
    _HOVER_STYLE = (
        f"background: {C.CARD_BG};"
        f"border: 1px solid {C.AMBER_DIM};"
        f"border-radius: {{r}}px;"
    )

    def __init__(self, block: TextBlock, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self._block = block
        self._active = False
        self._r = _Scale.px(8)
        self._build(block)
        self._set_style("idle")
        self.setCursor(Qt.PointingHandCursor)

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build(self, b: TextBlock) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Шапка
        self._header = CardHeader(b)
        self._header.copy_clicked.connect(lambda: self.copy_triggered.emit(b.index))
        root.addWidget(self._header)

        # Separator
        root.addWidget(_hline())

        # Тіло
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body)
        p = _Scale.px(11)
        body_layout.setContentsMargins(p, _Scale.px(9), p, _Scale.px(9))
        body_layout.setSpacing(_Scale.px(6))

        # Оригінал
        src_lang = b.lang  # 'en' | 'kr'
        src_ind = C.SRC_EN if src_lang == "en" else C.SRC_KR
        src_label = "англійська" if src_lang == "en" else "корейська"
        self._original_row = TextRow(src_label, b.original, src_ind, lang=src_lang)
        body_layout.addWidget(self._original_row)

        # Роздільник ↓
        body_layout.addWidget(DividerArrow())

        # Переклад
        self._translation_section = TranslationSection(b.translated)
        self._translation_section.translate_requested.connect(
            lambda: self.translate_triggered.emit(b.index)
        )
        body_layout.addWidget(self._translation_section)

        root.addWidget(body)

    # ── Стилі та стан ─────────────────────────────────────────────────────────

    def _set_style(self, state: str) -> None:
        template = {
            "idle":   self._IDLE_STYLE,
            "hover":  self._HOVER_STYLE,
            "active": self._ACTIVE_STYLE,
        }.get(state, self._IDLE_STYLE)
        css = template.replace("{r}", str(self._r))
        self.setStyleSheet(css)

    def set_active(self, active: bool) -> None:
        self._active = active
        self._set_style("active" if active else "idle")

    # ── Events ────────────────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.card_selected.emit(self._block.index)
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        if not self._active:
            self._set_style("hover")
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._active:
            self._set_style("idle")
        super().leaveEvent(event)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def set_translation(self, text: str) -> None:
        self._translation_section.set_translation(text)

    @property
    def block(self) -> TextBlock:
        return self._block


# ──────────────────────────────────────────────────────────────────────────────
# VocabChip — одне слово зі словника
# ──────────────────────────────────────────────────────────────────────────────

class VocabChip(QWidget):
    clicked = Signal(str, str)  # (src_word, ua_word)

    def __init__(self, src: str, ua: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self._src = src
        self._ua = ua
        self._build()
        self.setCursor(Qt.PointingHandCursor)

    def _build(self) -> None:
        layout = QHBoxLayout(self)
        p_h = _Scale.px(9)
        p_v = _Scale.px(4)
        layout.setContentsMargins(p_h, p_v, p_h, p_v)
        layout.setSpacing(_Scale.px(5))

        src_lbl = _label(self._src, color=C.TXT_DIM, mono=False, size=11.5)
        src_lbl.setWordWrap(False)
        src_lbl.setFont(QFont("Literata", math.ceil(_Scale.pt(11.5)), italic=True))

        arr = _label("→", color=C.TXT_DIM, size=9.0)
        arr.setWordWrap(False)

        ua_lbl = _label(self._ua, color=C.UA, size=11.5)
        ua_lbl.setWordWrap(False)

        layout.addWidget(src_lbl)
        layout.addWidget(arr)
        layout.addWidget(ua_lbl)

        self._apply_style(False)

    def _apply_style(self, hovered: bool) -> None:
        r = _Scale.px(5)
        bg = C.CARD_BG if not hovered else C.CARD_2
        border = C.AMBER_DIM if hovered else C.BORDER
        self.setStyleSheet(
            f"background: {bg};"
            f"border: 1px solid {border};"
            f"border-radius: {r}px;"
        )

    def enterEvent(self, event) -> None:
        self._apply_style(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._apply_style(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._src, self._ua)
        super().mousePressEvent(event)


# ──────────────────────────────────────────────────────────────────────────────
# FlowWidget — контейнер, що розкладає дочірні QWidget рядками (flow)
# ──────────────────────────────────────────────────────────────────────────────

class FlowWidget(QWidget):
    """
    Аналог CSS flexbox wrap. Розкладає вкладені віджети у рядки,
    переходячи на новий рядок коли ширина вичерпана.
    Перераховує розташування при resizeEvent.
    """

    _H_GAP = 5
    _V_GAP = 5

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._children: list[QWidget] = []
        self._cached_min_height: int = 0
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.MinimumExpanding)

    def add_widget(self, w: QWidget) -> None:
        w.setParent(self)
        self._children.append(w)
        w.show()
        self._relayout()

    def clear_widgets(self) -> None:
        for w in self._children:
            w.deleteLater()
        self._children.clear()
        self.setFixedHeight(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self, width: int | None = None) -> int:
        _Scale.init()
        h_gap: int = _Scale.px(self._H_GAP)
        v_gap: int = _Scale.px(self._V_GAP)
        
        # Визначаємо доступну ширину
        available: int = width if width is not None else self.width()
        
        # Якщо ширина надто мала, намагаємося використати мінімальну ширину батька
        if available <= 0:
            available = self.parentWidget().width() if self.parentWidget() else 200

        x: int = 0
        y: int = 0
        row_h: int = 0
        
        for w in self._children:
            if not w.isVisibleTo(self):
                continue
                
            w.adjustSize()
            hw = w.sizeHint().width()
            hh = w.sizeHint().height()
            
            # Додаємо елемент на новий рядок, якщо він не влазить по ширині
            if x > 0 and (x + hw) > available:
                x = 0
                y += row_h + v_gap
                row_h = 0
                
            # Проставляємо геометрію тільки якщо передали ширину для реального layouting 
            if width is None:
                w.setGeometry(QRect(x, y, hw, hh))
                
            x += hw + h_gap
            row_h = max(row_h, hh)

        total_h: int = y + row_h if self._children else 0
        
        if width is None:
            self._cached_min_height = total_h
            self.setMinimumHeight(total_h)
            
        return total_h
        
    def sizeHint(self) -> QSize:
        return QSize(self.width(), self._cached_min_height)
        
    def minimumSizeHint(self) -> QSize:
        return QSize(0, self._cached_min_height)


# ──────────────────────────────────────────────────────────────────────────────
# VocabSection — нижній блок словника сторінки
# ──────────────────────────────────────────────────────────────────────────────

class VocabSection(QWidget):
    word_clicked = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setObjectName("VocabSection")
        self.setStyleSheet(
            f"#VocabSection {{ background: {C.CARD_BG}; border-top: 1px solid {C.BORDER}; }}"
        )
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        p = _Scale.px(12)
        root.setContentsMargins(p, p, p, p)
        root.setSpacing(_Scale.px(8))

        # Заголовок
        hdr = QWidget()
        hdr.setStyleSheet("background: transparent;")
        hdr_layout = QHBoxLayout(hdr)
        hdr_layout.setContentsMargins(0, 0, 0, 0)
        hdr_layout.setSpacing(_Scale.px(8))
        title_lbl = _label("Словник сторінки", color=C.TXT_DIM, mono=False,
                            size=9.5, bold=True)
        title_lbl.setWordWrap(False)
        title_lbl.setFont(
            QFont("Syne", math.ceil(_Scale.pt(9.5)), QFont.Bold)
        )
        hdr_layout.addWidget(title_lbl)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"background: {C.BORDER}; border: none;")
        line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        line.setFixedHeight(1)
        hdr_layout.addWidget(line, stretch=1)
        root.addWidget(hdr)

        # FlowWidget для чіпів
        self._flow = FlowWidget()
        root.addWidget(self._flow)

        self._empty_lbl = _label(
            "Словник з'явиться після OCR…", color=C.TXT_DIM, size=10.5
        )
        root.addWidget(self._empty_lbl)

    def populate(self, vocab: list[tuple[str, str]]) -> None:
        """Заповнити словник парами (src, ua)."""
        self._flow.clear_widgets()
        dedup: dict[str, str] = {}
        for src, ua in vocab:
            if src and src not in dedup:
                dedup[src] = ua
        has = bool(dedup)
        self._empty_lbl.setVisible(not has)
        for src, ua in dedup.items():
            chip = VocabChip(src, ua)
            chip.clicked.connect(self.word_clicked)
            self._flow.add_widget(chip)

    def clear(self) -> None:
        self._flow.clear_widgets()
        self._empty_lbl.setVisible(True)


# ──────────────────────────────────────────────────────────────────────────────
# RPHeader — заголовок правої панелі + OCR badge
# ──────────────────────────────────────────────────────────────────────────────

class RPHeader(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setObjectName("RPHeader")
        self.setFixedHeight(_Scale.px(42))
        self.setStyleSheet(
            f"#RPHeader {{ background: {C.WARM_DARK};"
            f" border-bottom: 1px solid {C.BORDER}; }}"
        )
        self._build()

    def _build(self) -> None:
        root = QHBoxLayout(self)
        p = _Scale.px(14)
        root.setContentsMargins(p, 0, p, 0)
        root.setSpacing(_Scale.px(10))

        self._title = _label("Текст сторінки", color=C.TXT_MAIN,
                              size=11.5, bold=True)
        self._title.setFont(QFont("Syne", math.ceil(_Scale.pt(11.5)), QFont.Bold))
        self._title.setWordWrap(False)
        root.addWidget(self._title)

        root.addStretch(1)

        # OCR badge
        self._ocr_badge = QWidget()
        self._ocr_badge.setObjectName("OcrBadge")
        self._ocr_badge.setStyleSheet(
            "#OcrBadge {"
            f"  background: {C.GREEN}18;"
            f"  border: 1px solid {C.GREEN}44;"
            f"  border-radius: {_Scale.px(14)}px;"
            "}"
        )
        badge_layout = QHBoxLayout(self._ocr_badge)
        badge_layout.setContentsMargins(_Scale.px(9), _Scale.px(3),
                                         _Scale.px(9), _Scale.px(3))
        badge_layout.setSpacing(_Scale.px(5))

        self._badge_dot = _label("●", color=C.GREEN_BRIGHT, mono=True, size=8.0)
        self._badge_dot.setFixedWidth(_Scale.px(10))
        self._badge_text = _label("PaddleOCR", color=C.GREEN_BRIGHT, mono=True, size=8.5)
        self._badge_text.setWordWrap(False)

        badge_layout.addWidget(self._badge_dot)
        badge_layout.addWidget(self._badge_text)
        root.addWidget(self._ocr_badge)

    # Публічний API
    def set_ocr_state(self, state: str, msg: Optional[str] = None) -> None:
        _states = {
            "ready":  (C.GREEN_BRIGHT, C.GREEN,   "PaddleOCR"),
            "busy":   (C.AMBER,        C.AMBER_DIM, "Обробка…"),
            "error":  (C.RED,          C.RED,      "OCR помилка"),
            "off":    (C.TXT_DIM,      C.BORDER,   "OCR вимкнений"),
        }
        fg, border_base, default_text = _states.get(state, _states["off"])
        text = msg or default_text
        self._badge_dot.setStyleSheet(f"color: {fg}; background: transparent;")
        self._badge_text.setStyleSheet(f"color: {fg}; background: transparent;")
        self._badge_text.setText(text)
        self._ocr_badge.setStyleSheet(
            "#OcrBadge {"
            f"  background: {fg}18;"
            f"  border: 1px solid {fg}44;"
            f"  border-radius: {_Scale.px(14)}px;"
            "}"
        )


# ──────────────────────────────────────────────────────────────────────────────
# FilterBar — рядок чіпів фільтрів
# ──────────────────────────────────────────────────────────────────────────────

class FilterBar(QWidget):
    filter_changed = Signal(str)   # 'all' | 'dialog' | 'monologue' | 'sfx' | 'system'

    _FILTERS = [
        ("all",       "Всі"),
        ("dialog",    "Діалог"),
        ("monologue", "Монолог"),
        ("sfx",       "SFX"),
        ("system",    "Система"),
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setObjectName("FilterBar")
        self.setMinimumHeight(_Scale.px(38))
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.MinimumExpanding)
        self.setStyleSheet(
            f"#FilterBar {{ background: {C.WARM_DARK};"
            f" border-bottom: 1px solid {C.BORDER}; }}"
        )
        self._current = "all"
        self._btns: dict[str, QPushButton] = {}
        self._counts: dict[str, int] = {}
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        p = _Scale.px(10)
        root.setContentsMargins(p, _Scale.px(6), p, _Scale.px(6))
        root.setSpacing(0)
        
        self._flow = FlowWidget()
        root.addWidget(self._flow)

        for key, label in self._FILTERS:
            btn = QPushButton(label)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFont(_font("Syne", 10.0, QFont.Bold))
            btn.setFixedHeight(_Scale.px(26))
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, k=key: self._on_click(k))
            self._btns[key] = btn
            self._flow.add_widget(btn)

        self._apply_styles()

    def _apply_styles(self) -> None:
        r = _Scale.px(4)
        for key, btn in self._btns.items():
            count = self._counts.get(key, 0)
            base_label = dict(self._FILTERS)[key]
            label = f"{base_label} ({count})" if key == "all" else (
                f"{base_label} · {count}" if count > 0 and key != "all" else base_label
            )
            btn.setText(label)

            if key == self._current:
                btn.setStyleSheet(
                    f"QPushButton {{"
                    f"  background: {C.AMBER}22;"
                    f"  color: {C.AMBER};"
                    f"  border: 1px solid {C.AMBER}44;"
                    f"  border-radius: {r}px;"
                    f"  padding: 0 {_Scale.px(10)}px;"
                    f"}}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{"
                    f"  background: transparent;"
                    f"  color: {C.TXT_DIM};"
                    f"  border: 1px solid {C.BORDER};"
                    f"  border-radius: {r}px;"
                    f"  padding: 0 {_Scale.px(10)}px;"
                    f"}}"
                    f"QPushButton:hover {{"
                    f"  color: {C.TXT_MAIN};"
                    f"  background: {C.CARD_BG};"
                    f"}}"
                )

    def _on_click(self, key: str) -> None:
        if key == self._current:
            return
        self._current = key
        self._apply_styles()
        self.filter_changed.emit(key)

    def update_counts(self, counts: dict[str, int]) -> None:
        """Оновити лічильники після populate()."""
        self._counts = counts
        self._apply_styles()

    def set_filter(self, key: str) -> None:
        if key in self._btns:
            self._on_click(key)

    @property
    def current_filter(self) -> str:
        return self._current


# ──────────────────────────────────────────────────────────────────────────────
# PairsScrollArea — прокручувальний список карток
# ──────────────────────────────────────────────────────────────────────────────

class PairsScrollArea(QScrollArea):
    card_clicked = Signal(int)
    copy_triggered = Signal(int)
    translate_triggered = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setSizeAdjustPolicy(QAbstractScrollArea.AdjustToContents)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet(
            f"background: {C.PANEL_BG}; border: none;"
        )

        # Внутрішній контейнер
        self._inner = QWidget()
        self._inner.setObjectName("InnerList")
        self._inner.setStyleSheet(f"background: {C.PANEL_BG};")
        self._layout = QVBoxLayout(self._inner)
        p = _Scale.px(10)
        self._layout.setContentsMargins(p, p, p, p)
        self._layout.setSpacing(_Scale.px(8))
        self._layout.addStretch(1)
        self.setWidget(self._inner)

        self._cards: list[TextPairCard] = []
        self._visible_kind: str = "all"

    # ── Наповнення ────────────────────────────────────────────────────────────

    def populate(self, blocks: list[TextBlock]) -> None:
        self._clear_cards()
        for b in blocks:
            self._add_card(b)
        self._apply_filter(self._visible_kind)

    def append_block(self, block: TextBlock) -> None:
        self._add_card(block)
        self._apply_filter(self._visible_kind)

    def _add_card(self, b: TextBlock) -> None:
        card = TextPairCard(b)
        card.card_selected.connect(self.card_clicked)
        card.copy_triggered.connect(self.copy_triggered)
        card.translate_triggered.connect(self.translate_triggered)
        # Вставляємо перед stretch-ом
        idx = self._layout.count() - 1
        self._layout.insertWidget(idx, card)
        self._cards.append(card)

    def _clear_cards(self) -> None:
        for card in self._cards:
            self._layout.removeWidget(card)
            card.deleteLater()
        self._cards.clear()

    # ── Фільтрація ───────────────────────────────────────────────────────────

    def apply_filter(self, kind: str) -> None:
        self._visible_kind = kind
        self._apply_filter(kind)

    def _apply_filter(self, kind: str) -> None:
        for card in self._cards:
            visible = (kind == "all" or card.block.kind == kind)
            card.setVisible(visible)

    def get_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {"all": len(self._cards)}
        for card in self._cards:
            k = card.block.kind
            counts[k] = counts.get(k, 0) + 1
        return counts

    # ── Виділення ─────────────────────────────────────────────────────────────

    def highlight_card(self, index: int) -> None:
        """Підсвітити картку з block.index == index і прокрутити до неї."""
        for card in self._cards:
            is_target = card.block.index == index
            card.set_active(is_target)
            if is_target:
                self._scroll_to(card)

    def _scroll_to(self, card: QWidget) -> None:
        self.ensureWidgetVisible(card, _Scale.px(20), _Scale.px(20))

    # ── Оновлення перекладу ───────────────────────────────────────────────────

    def set_translation(self, index: int, text: str) -> None:
        for card in self._cards:
            if card.block.index == index:
                card.set_translation(text)
                return

    # ── Клавіатурна навігація ─────────────────────────────────────────────────

    def navigate(self, direction: int) -> None:
        """direction: -1 вгору, +1 вниз."""
        visible = [c for c in self._cards if c.isVisible()]
        if not visible:
            return
        active = [c for c in visible if c._active]
        if not active:
            visible[0].card_selected.emit(visible[0].block.index)
            return
        cur_idx = visible.index(active[0])
        nxt_idx = max(0, min(cur_idx + direction, len(visible) - 1))
        if nxt_idx != cur_idx:
            visible[nxt_idx].card_selected.emit(visible[nxt_idx].block.index)


# ──────────────────────────────────────────────────────────────────────────────
# EmptyState — відображення коли блоки відсутні
# ──────────────────────────────────────────────────────────────────────────────

class EmptyState(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(_Scale.px(10))

        icon_lbl = QLabel("📖")
        icon_lbl.setFont(QFont("Segoe UI Emoji", math.ceil(_Scale.pt(32))))
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_lbl.setStyleSheet("background: transparent;")

        hint_lbl = _label(
            "Завантажте розділ і натисніть «Розпізнати»\n"
            "— тут з'являться оригінальний текст і переклад.",
            color=C.TXT_DIM, size=11.0,
        )
        hint_lbl.setAlignment(Qt.AlignCenter)

        layout.addWidget(icon_lbl)
        layout.addWidget(hint_lbl)
        self.setStyleSheet(f"background: {C.PANEL_BG};")


# ──────────────────────────────────────────────────────────────────────────────
# TranslationView — головний публічний клас
# ──────────────────────────────────────────────────────────────────────────────

class TranslationView(QWidget):
    """
    Повна права панель:
      RPHeader → FilterBar → PairsScrollArea → VocabSection

    Адаптивна ширина:
      За замовчуванням мінімум — _Scale.px(300),
      preferredWidth() повертає _Scale.px(380), що QSplitter
      може розтягувати. sizeHint() підтримує адекватне початкове
      розбиття при будь-якому DPI.
    """

    # ── Сигнали ───────────────────────────────────────────────────────────────
    card_clicked      = Signal(int)        # index → reader_view
    vocab_word_clicked= Signal(str, str)   # (src, ua)
    translate_requested = Signal(int)      # index → worker
    copy_triggered     = Signal(int)       # index

    # ── Константи ─────────────────────────────────────────────────────────────
    _BASE_MIN_W  = 280
    _BASE_PREF_W = 380

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setObjectName("TranslationView")
        self._build_ui()
        self._connect_signals()
        self._update_empty_state(True)
        self.setMinimumWidth(_Scale.px(self._BASE_MIN_W))

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.setStyleSheet(
            f"#TranslationView {{"
            f"  background: {C.WARM_DARK};"
            f"  border-left: 1px solid {C.BORDER};"
            f"}}"
        )

        # Заголовок
        self._rp_header = RPHeader()
        root.addWidget(self._rp_header)

        # Рядок фільтрів
        self._filter_bar = FilterBar()
        root.addWidget(self._filter_bar)

        # Порожній стан — видимий поки нема блоків
        self._empty_state = EmptyState()
        root.addWidget(self._empty_state, stretch=1)

        # Прокручуваний список карток (спочатку прихований)
        self._scroll = PairsScrollArea()
        self._scroll.setVisible(False)
        root.addWidget(self._scroll, stretch=1)

        # Словник
        self._vocab = VocabSection()
        root.addWidget(self._vocab)

    def _connect_signals(self) -> None:
        self._scroll.card_clicked.connect(self.card_clicked)
        self._scroll.copy_triggered.connect(self.copy_triggered)
        self._scroll.translate_triggered.connect(self.translate_requested)
        self._filter_bar.filter_changed.connect(self._on_filter_changed)
        self._vocab.word_clicked.connect(self.vocab_word_clicked)

    # ── Стани ─────────────────────────────────────────────────────────────────

    def _update_empty_state(self, empty: bool) -> None:
        self._empty_state.setVisible(empty)
        self._scroll.setVisible(not empty)

    # ── Сигнальні слоти ───────────────────────────────────────────────────────

    def _on_filter_changed(self, kind: str) -> None:
        self._scroll.apply_filter(kind)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def populate(self, blocks: list[TextBlock]) -> None:
        """
        Повністю замінює вміст панелі переданим списком TextBlock.
        Також оновлює словник та лічильники фільтрів.
        """
        self._scroll.populate(blocks)

        # Зібрати все vocab
        all_vocab: list[tuple[str, str]] = []
        for b in blocks:
            all_vocab.extend(b.vocab)
        self._vocab.populate(all_vocab)

        counts = self._scroll.get_counts()
        self._filter_bar.update_counts(counts)

        self._update_empty_state(len(blocks) == 0)

    def append_block(self, block: TextBlock) -> None:
        """
        Додає один TextBlock (корисно для streaming OCR).
        Автоматично відображає панель якщо вона була порожня.
        """
        self._scroll.append_block(block)
        self._vocab.populate(block.vocab)  # тільки нові
        counts = self._scroll.get_counts()
        self._filter_bar.update_counts(counts)
        self._update_empty_state(False)

    def clear(self) -> None:
        """Очистити всі картки та словник. Показати порожній стан."""
        self._scroll.populate([])
        self._vocab.clear()
        self._filter_bar.update_counts({"all": 0})
        self._update_empty_state(True)

    def highlight_card(self, index: int) -> None:
        """Прокрутити до картки index та підсвітити її."""
        self._scroll.highlight_card(index)

    def set_translation(self, index: int, text: str) -> None:
        """Оновити переклад у картці з block.index == index."""
        self._scroll.set_translation(index, text)

    def set_ocr_state(self, state: str, msg: Optional[str] = None) -> None:
        """Передати стан OCR у badge заголовка."""
        self._rp_header.set_ocr_state(state, msg)

    def set_filter(self, kind: str) -> None:
        """Встановити фільтр програмно (наприклад з головного вікна)."""
        self._filter_bar.set_filter(kind)

    def navigate_cards(self, direction: int) -> None:
        """
        Клавіатурна навігація між картками: -1 вгору, +1 вниз.
        Призначена для прив'язки клавіш ↑/↓ у main_window.
        """
        self._scroll.navigate(direction)

    def sizeHint(self) -> "QSize":
        _Scale.init()
        return QSize(_Scale.px(self._BASE_PREF_W), 600)

    def minimumSizeHint(self) -> "QSize":
        _Scale.init()
        return QSize(_Scale.px(self._BASE_MIN_W), 400)
