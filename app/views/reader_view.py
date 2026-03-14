"""
reader_view.py — Панель перегляду сторінок манґи

Структура (зверху донизу):
  ┌──────────────────────────────────────────────────────┐
  │  ViewerTopBar  (назва, навігація ◀▶, масштаб)       │
  ├──────────────────────────────────────────────────────│
  │  MangaCanvas  (QGraphicsView + MangaScene)           │
  │    └─ QGraphicsPixmapItem   (сторінка)               │
  │    └─ BubbleOverlayItem × N (bbox бульбашок)         │
  └──────────────────────────────────────────────────────┘

Масштабування та DPI:
  Використовує той самий _Scale helper що і translation_view.
  Зображення відображається через QGraphicsView:
    - fitInView() при першому завантаженні та resize
    - Ручний zoom через Ctrl+Scroll, кнопки +/-, клавіші +/-
    - Zoom обмежений діапазоном [MIN_ZOOM .. MAX_ZOOM]
    - При fitInView рамка залишається видимою (10px margin)

Публічний API ReaderView:
  show_page(pixmap: QPixmap, index: int, total: int)
      — відобразити сторінку; автоматично fitInView
  show_loading(show: bool)
      — показати/приховати оверлей завантаження (Spinner)
  set_chapter_title(title: str)
      — оновити підпис у topbar
  clear_overlays()
      — видалити всі bbox-оверлеї бульбашок
  set_overlays(blocks: list[BubbleOverlay])
      — накласти bbox прямокутники/еліпси бульбашок
  highlight_bubble(index: int)
      — підсвітити бульбашку з block.index == index
  set_page_index(current: int, total: int)
      — оновити лічильник без перезавантаження картинки

Сигнали:
  page_prev_requested()       → перейти на попередню сторінку
  page_next_requested()       → перейти на наступну сторінку
  bubble_clicked(index: int)  → бульбашка клікнута → translation_view
  zoom_changed(factor: float) → для відображення у footer
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QLineF,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    Signal,
    QTimer,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsOpacityEffect,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


# ──────────────────────────────────────────────────────────────────────────────
# _Scale — DPI-aware helper (спільний з translation_view)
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

    @classmethod
    def ratio(cls) -> float:
        return cls._ratio


# ──────────────────────────────────────────────────────────────────────────────
# Кольори
# ──────────────────────────────────────────────────────────────────────────────

class C:
    WARM_DARK  = "#1c1814"
    CANVAS_BG  = "#111008"
    PANEL_BG   = "#17140f"
    CARD_BG    = "#1f1b14"
    CARD_2     = "#252018"
    BORDER     = "#2e2820"
    AMBER      = "#e8a020"
    AMBER_DIM  = "#8a5e10"
    TXT_MAIN   = "#f0ead8"
    TXT_DIM    = "#7a6e58"
    TXT_MID    = "#b0a488"
    RED        = "#c8342a"
    GREEN      = "#5ec890"


def _font(family: str, size_pt: float, weight: int = QFont.Normal) -> QFont:
    f = QFont(family, math.ceil(_Scale.pt(size_pt)))
    f.setWeight(weight)
    return f


def _icon_btn(icon: str, tooltip: str, size: int = 28) -> QPushButton:
    s = _Scale.px(size)
    btn = QPushButton(icon)
    btn.setToolTip(tooltip)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFixedSize(s, s)
    btn.setFont(_font("Segoe UI Emoji", 12.0))
    btn.setStyleSheet(
        "QPushButton {"
        f"  background: transparent; color: {C.TXT_DIM};"
        f"  border: 1px solid {C.BORDER}; border-radius: {_Scale.px(5)}px;"
        "}"
        f"QPushButton:hover  {{ background: {C.CARD_BG}; color: {C.TXT_MAIN};"
        f"  border-color: {C.AMBER_DIM}; }}"
        "QPushButton:pressed { background: #1a1510; }"
        "QPushButton:disabled { color: #3a3430; border-color: #1e1c18; }"
    )
    return btn


# ──────────────────────────────────────────────────────────────────────────────
# BubbleOverlay — дані для накладення одного bbox бульбашки
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class BubbleOverlay:
    """Опис однієї бульбашки для відображення на canvas."""
    index: int                          # відповідає TextBlock.index
    bbox: tuple[int, int, int, int]     # (x, y, w, h) у пікселях зображення
    label: str = ""                     # "#1", "#2"…
    ellipse: bool = True                # True → еліпс, False → прямокутник


# ──────────────────────────────────────────────────────────────────────────────
# BubbleItem — QGraphicsItem для одного bbox on-canvas
# ──────────────────────────────────────────────────────────────────────────────

class BubbleItem(QGraphicsItem):
    """
    Кастомний QGraphicsItem — рисує еліпс/прямокутник bbox бульбашки,
    порядковий номер і реагує на клік/hover.
    """

    _PEN_IDLE   = QPen(QColor("#e8a02066"), 1.5)
    _PEN_HOVER  = QPen(QColor("#e8a020cc"), 2.0)
    _PEN_ACTIVE = QPen(QColor("#e8a020"),   2.5)
    _BRUSH_IDLE   = QBrush(QColor("#e8a02008"))
    _BRUSH_HOVER  = QBrush(QColor("#e8a02018"))
    _BRUSH_ACTIVE = QBrush(QColor("#e8a02028"))

    def __init__(
        self,
        overlay: BubbleOverlay,
        clicked_cb,          # callable(index: int)
        parent: QGraphicsItem | None = None,
    ) -> None:
        super().__init__(parent)
        self._overlay = overlay
        self._clicked_cb = clicked_cb
        self._active = False
        self._hovered = False

        x, y, w, h = overlay.bbox
        self._rect = QRectF(x, y, w, h)

        self.setAcceptHoverEvents(True)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Бульбашка #{overlay.index + 1}")
        self.setZValue(10)

    # ── QGraphicsItem interface ───────────────────────────────────────────────

    def boundingRect(self) -> QRectF:
        margin = 4.0
        return self._rect.adjusted(-margin, -margin, margin, margin)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)

        if self._active:
            pen, brush = self._PEN_ACTIVE, self._BRUSH_ACTIVE
        elif self._hovered:
            pen, brush = self._PEN_HOVER, self._BRUSH_HOVER
        else:
            pen, brush = self._PEN_IDLE, self._BRUSH_IDLE

        painter.setPen(pen)
        painter.setBrush(brush)

        if self._overlay.ellipse:
            painter.drawEllipse(self._rect)
        else:
            r = min(self._rect.width(), self._rect.height()) * 0.15
            painter.drawRoundedRect(self._rect, r, r)

        # Бейдж з номером (верхній правий кут)
        if self._overlay.label:
            badge_r = _Scale.px(9)
            bx = self._rect.right() - badge_r
            by = self._rect.top() - badge_r
            badge_rect = QRectF(bx - badge_r, by - badge_r, badge_r * 2, badge_r * 2)

            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(C.AMBER))
            painter.drawEllipse(badge_rect)

            painter.setPen(QColor("#0f0e0d"))
            f = QFont("JetBrains Mono", max(7, int(_Scale.pt(7))))
            f.setWeight(QFont.Bold)
            painter.setFont(f)
            painter.drawText(badge_rect, Qt.AlignCenter, self._overlay.label)

        painter.restore()

    # ── Events ────────────────────────────────────────────────────────────────

    def hoverEnterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().hoverLeaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._clicked_cb(self._overlay.index)
        super().mousePressEvent(event)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setZValue(20 if active else 10)
        self.update()


# ──────────────────────────────────────────────────────────────────────────────
# LoadingOverlay — спінер поверх сцени під час завантаження
# ──────────────────────────────────────────────────────────────────────────────

class LoadingOverlay(QWidget):
    """
    Абсолютно позиційний QWidget поверх MangaCanvas.
    Анімований спінер + текст.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self._angle = 0
        self._build()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(_Scale.px(14))

        self._spinner_lbl = QLabel()
        sp = _Scale.px(42)
        self._spinner_lbl.setFixedSize(sp, sp)
        self._spinner_lbl.setAlignment(Qt.AlignCenter)

        self._text_lbl = QLabel("Завантаження…")
        self._text_lbl.setFont(_font("JetBrains Mono", 11.0))
        self._text_lbl.setStyleSheet(f"color: {C.TXT_DIM};")
        self._text_lbl.setAlignment(Qt.AlignCenter)

        layout.addWidget(self._spinner_lbl, alignment=Qt.AlignCenter)
        layout.addWidget(self._text_lbl)

    def _tick(self) -> None:
        self._angle = (self._angle + 12) % 360
        self._spinner_lbl.repaint()
        self._draw_spinner()

    def _draw_spinner(self) -> None:
        sp = _Scale.px(42)
        px = QPixmap(sp, sp)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(C.AMBER), _Scale.px(3), Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.translate(sp / 2, sp / 2)
        p.rotate(self._angle)
        span = 270 * 16
        r = sp // 2 - _Scale.px(3)
        p.drawArc(-r, -r, r * 2, r * 2, 90 * 16, -span)
        p.end()
        self._spinner_lbl.setPixmap(px)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 180))
        p.end()

    def set_visible(self, visible: bool, text: str = "Завантаження…") -> None:
        self._text_lbl.setText(text)
        if visible:
            self._draw_spinner()
            self._timer.start(40)
            self.show()
            self.raise_()
        else:
            self._timer.stop()
            self.hide()

    def resizeEvent(self, event) -> None:
        if self.parent():
            self.setGeometry(self.parent().rect())  # type: ignore[union-attr]
        super().resizeEvent(event)


# ──────────────────────────────────────────────────────────────────────────────
# MangaScene — QGraphicsScene зі сторінкою та накладками
# ──────────────────────────────────────────────────────────────────────────────

class MangaScene(QGraphicsScene):
    """
    Сцена містить:
      - один QGraphicsPixmapItem (сторінка)
      - N BubbleItem-ів (bbox накладки)
    """

    bubble_clicked = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._page_item: Optional[QGraphicsPixmapItem] = None
        self._bubble_items: list[BubbleItem] = []
        self.setBackgroundBrush(QBrush(QColor(C.CANVAS_BG)))

    # ── Сторінка ──────────────────────────────────────────────────────────────

    def set_page(self, pixmap: QPixmap) -> None:
        """Встановити або замінити зображення сторінки."""
        if self._page_item:
            self.removeItem(self._page_item)

        self._page_item = QGraphicsPixmapItem(pixmap)
        self._page_item.setTransformationMode(Qt.SmoothTransformation)
        self._page_item.setZValue(0)
        self.addItem(self._page_item)
        self.setSceneRect(self._page_item.boundingRect())
        self.clear_overlays()

    def clear_page(self) -> None:
        if self._page_item:
            self.removeItem(self._page_item)
            self._page_item = None
        self.clear_overlays()

    @property
    def page_pixmap(self) -> Optional[QPixmap]:
        return self._page_item.pixmap() if self._page_item else None

    # ── Накладки (bbox бульбашок) ─────────────────────────────────────────────

    def set_overlays(self, overlays: list[BubbleOverlay]) -> None:
        self.clear_overlays()
        for ov in overlays:
            item = BubbleItem(ov, self._on_bubble_clicked)
            self.addItem(item)
            self._bubble_items.append(item)

    def clear_overlays(self) -> None:
        for item in self._bubble_items:
            self.removeItem(item)
        self._bubble_items.clear()

    def highlight_bubble(self, index: int) -> None:
        for item in self._bubble_items:
            item.set_active(item._overlay.index == index)

    def _on_bubble_clicked(self, index: int) -> None:
        self.bubble_clicked.emit(index)


# ──────────────────────────────────────────────────────────────────────────────
# MangaCanvas — QGraphicsView з підтримкою zoom та pan
# ──────────────────────────────────────────────────────────────────────────────

class MangaCanvas(QGraphicsView):
    """
    Основна область перегляду.

    Zoom:
      - Ctrl+Scroll: плавний zoom (step = 1.12 за тік)
      - Кнопки +/- або Ctrl++/Ctrl+-
      - Fit (клавіша F або кнопка □): fitInView
      - Межі: [MIN_ZOOM=0.05 .. MAX_ZOOM=8.0]

    Pan:
      - Середня кнопка миші або Spacebar+ЛКМ: pan вручну
      - ScrollBar-и при zoom > fit

    Сигнали:
      zoom_factor_changed(float): поточний масштаб
      bubble_clicked(int):        індекс бульбашки
    """

    zoom_factor_changed = Signal(float)
    bubble_clicked      = Signal(int)

    MIN_ZOOM  = 0.05
    MAX_ZOOM  = 8.0
    ZOOM_STEP = 1.12

    def __init__(self, scene: MangaScene, parent: QWidget | None = None) -> None:
        super().__init__(scene, parent)
        _Scale.init()
        self._scene = scene
        self._scene.bubble_clicked.connect(self.bubble_clicked)

        self._zoom_factor: float = 1.0
        self._fit_on_next_show: bool = True
        self._panning: bool = False
        self._pan_start: QPointF = QPointF()
        self._space_held: bool = False

        self._setup_view()
        self._setup_scroll()

    def _setup_view(self) -> None:
        self.setRenderHints(
            QPainter.Antialiasing
            | QPainter.SmoothPixmapTransform
            | QPainter.TextAntialiasing
        )
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet(f"background: {C.CANVAS_BG}; border: none;")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setInteractive(True)

    def _setup_scroll(self) -> None:
        for sb in (self.verticalScrollBar(), self.horizontalScrollBar()):
            sb.setStyleSheet(
                "QScrollBar {"
                f"  background: {C.PANEL_BG};"
                "  border: none;"
                "}"
                "QScrollBar:vertical { width: 6px; }"
                "QScrollBar:horizontal { height: 6px; }"
                "QScrollBar::handle {"
                f"  background: {C.BORDER}; border-radius: 3px;"
                "}"
                "QScrollBar::handle:hover {"
                f"  background: {C.AMBER_DIM};"
                "}"
                "QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }"
            )

    # ── Zoom ──────────────────────────────────────────────────────────────────

    def zoom_in(self) -> None:
        self._apply_zoom(self.ZOOM_STEP)

    def zoom_out(self) -> None:
        self._apply_zoom(1.0 / self.ZOOM_STEP)

    def zoom_reset(self) -> None:
        """Скинути до 100%."""
        self._set_zoom(1.0)

    def zoom_fit(self) -> None:
        """Масштабувати щоб сторінка влітала у вікно."""
        if self._scene.page_pixmap is None:
            return
        scene_rect = self._scene.sceneRect()
        if scene_rect.isEmpty():
            return
        margin = _Scale.px(24)
        view_rect = self.viewport().rect().adjusted(margin, margin, -margin, -margin)
        if view_rect.width() <= 0 or view_rect.height() <= 0:
            return
        w_ratio = view_rect.width()  / scene_rect.width()
        h_ratio = view_rect.height() / scene_rect.height()
        factor = min(w_ratio, h_ratio)
        self._set_zoom(factor)

    def _apply_zoom(self, factor: float) -> None:
        new_factor = max(self.MIN_ZOOM, min(self._zoom_factor * factor, self.MAX_ZOOM))
        self._set_zoom(new_factor)

    def _set_zoom(self, factor: float) -> None:
        factor = max(self.MIN_ZOOM, min(factor, self.MAX_ZOOM))
        if abs(factor - self._zoom_factor) < 1e-6:
            return
        self._zoom_factor = factor
        t = QTransform()
        t.scale(factor, factor)
        self.setTransform(t)
        self._fit_on_next_show = False
        self.zoom_factor_changed.emit(factor)

    def current_zoom(self) -> float:
        return self._zoom_factor

    # ── Pan (середня кнопка / Spacebar) ───────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton or (
            event.button() == Qt.LeftButton and self._space_held
        ):
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(
                int(self.horizontalScrollBar().value() - delta.x())
            )
            self.verticalScrollBar().setValue(
                int(self.verticalScrollBar().value() - delta.y())
            )
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._panning:
            self._panning = False
            self.setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ── Wheel (Ctrl+Scroll = zoom, Scroll = scroll) ───────────────────────────

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            steps = delta / 120.0
            factor = self.ZOOM_STEP ** steps
            self._apply_zoom(factor)
            event.accept()
        else:
            super().wheelEvent(event)

    # ── Keyboard ──────────────────────────────────────────────────────────────

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space:
            self._space_held = True
            self.setCursor(Qt.OpenHandCursor)
        elif event.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_in()
        elif event.key() == Qt.Key_Minus:
            self.zoom_out()
        elif event.key() == Qt.Key_F:
            self.zoom_fit()
        elif event.key() == Qt.Key_0:
            self.zoom_reset()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key_Space:
            self._space_held = False
            self.setCursor(Qt.ArrowCursor)
        super().keyReleaseEvent(event)

    # ── Auto-fit при resize ───────────────────────────────────────────────────

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_on_next_show and self._scene.page_pixmap is not None:
            QTimer.singleShot(0, self.zoom_fit)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._fit_on_next_show and self._scene.page_pixmap is not None:
            QTimer.singleShot(0, self.zoom_fit)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def on_new_page(self) -> None:
        """Викликається після set_page — скидає zoom та виконує fit."""
        self._fit_on_next_show = True
        QTimer.singleShot(30, self.zoom_fit)


# ──────────────────────────────────────────────────────────────────────────────
# ViewerTopBar — назва + навігація ◀▶ + лічильник + zoom-панель
# ──────────────────────────────────────────────────────────────────────────────

class ViewerTopBar(QWidget):
    """
    ┌─ Назва манґи · Розділ N ──────── [◀] Стор. X/N [▶] ──── [-] 100% [+] [□]─┐
    """

    page_prev_requested = Signal()
    page_next_requested = Signal()
    zoom_in_requested   = Signal()
    zoom_out_requested  = Signal()
    zoom_fit_requested  = Signal()
    zoom_reset_requested= Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setObjectName("ViewerTopBar")
        self.setFixedHeight(_Scale.px(40))
        self.setStyleSheet(
            "#ViewerTopBar {"
            f"  background: {C.WARM_DARK};"
            f"  border-bottom: 1px solid {C.BORDER};"
            "}"
        )
        self._build()

    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(_Scale.px(12), 0, _Scale.px(12), 0)
        root.setSpacing(_Scale.px(8))

        # ── Назва манґи ───────────────────────────────────────────────────────
        self._lbl_title = QLabel("—")
        self._lbl_title.setFont(_font("Syne", 11.0, QFont.DemiBold))
        self._lbl_title.setStyleSheet(f"color: {C.TXT_MID}; background: transparent;")
        self._lbl_title.setWordWrap(False)
        root.addWidget(self._lbl_title, stretch=1)

        # ── Навігація ─────────────────────────────────────────────────────────
        self._btn_prev = _icon_btn("←", "Попередня сторінка (←)")
        self._btn_prev.clicked.connect(self.page_prev_requested)
        root.addWidget(self._btn_prev)

        self._lbl_page = QLabel("–")
        self._lbl_page.setFont(_font("JetBrains Mono", 11.0))
        self._lbl_page.setStyleSheet(f"color: {C.TXT_MID}; background: transparent;")
        self._lbl_page.setAlignment(Qt.AlignCenter)
        self._lbl_page.setMinimumWidth(_Scale.px(90))
        root.addWidget(self._lbl_page)

        self._btn_next = _icon_btn("→", "Наступна сторінка (→)")
        self._btn_next.clicked.connect(self.page_next_requested)
        root.addWidget(self._btn_next)

        # ── Роздільник ────────────────────────────────────────────────────────
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFixedHeight(_Scale.px(22))
        sep.setStyleSheet(f"color: {C.BORDER};")
        root.addWidget(sep)

        # ── Zoom ──────────────────────────────────────────────────────────────
        self._btn_zoom_out = _icon_btn("−", "Зменшити (Ctrl+−)")
        self._btn_zoom_out.clicked.connect(self.zoom_out_requested)
        root.addWidget(self._btn_zoom_out)

        self._lbl_zoom = QLabel("100%")
        self._lbl_zoom.setFont(_font("JetBrains Mono", 10.5))
        self._lbl_zoom.setStyleSheet(f"color: {C.TXT_DIM}; background: transparent;")
        self._lbl_zoom.setAlignment(Qt.AlignCenter)
        self._lbl_zoom.setFixedWidth(_Scale.px(52))
        root.addWidget(self._lbl_zoom)

        self._btn_zoom_in = _icon_btn("+", "Збільшити (Ctrl++)")
        self._btn_zoom_in.clicked.connect(self.zoom_in_requested)
        root.addWidget(self._btn_zoom_in)

        self._btn_fit = _icon_btn("⛶", "Вмістити (F)", size=26)
        self._btn_fit.setFont(_font("Segoe UI Symbol", 11.0))
        self._btn_fit.clicked.connect(self.zoom_fit_requested)
        root.addWidget(self._btn_fit)

        self._btn_reset = _icon_btn("1:1", "100% (0)", size=32)
        self._btn_reset.setFont(_font("JetBrains Mono", 8.0, QFont.Bold))
        self._btn_reset.clicked.connect(self.zoom_reset_requested)
        root.addWidget(self._btn_reset)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def set_title(self, title: str) -> None:
        self._lbl_title.setText(title)

    def set_page_info(self, current: int, total: int) -> None:
        if total <= 0:
            self._lbl_page.setText("–")
            self._btn_prev.setEnabled(False)
            self._btn_next.setEnabled(False)
        else:
            page_html = (
                f"<span style='color:{C.AMBER};font-family:JetBrains Mono'>{current}</span>"
                f"<span style='color:{C.TXT_DIM}'> / {total}</span>"
            )
            self._lbl_page.setText(page_html)
            self._lbl_page.setTextFormat(Qt.RichText)
            self._btn_prev.setEnabled(current > 1)
            self._btn_next.setEnabled(current < total)

    def set_zoom_label(self, factor: float) -> None:
        pct = round(factor * 100)
        self._lbl_zoom.setText(f"{pct}%")


# ──────────────────────────────────────────────────────────────────────────────
# EmptyCanvas — заглушка «немає зображення»
# ──────────────────────────────────────────────────────────────────────────────

class EmptyCanvas(QWidget):
    """Відображається замість MangaCanvas поки немає сторінки."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setStyleSheet(f"background: {C.CANVAS_BG};")
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(_Scale.px(12))

        icon = QLabel("📖")
        icon.setFont(QFont("Segoe UI Emoji", math.ceil(_Scale.pt(40))))
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("background: transparent;")

        hint = QLabel(
            "Вставте URL або виберіть папку\n"
            "і натисніть «⬇ Завантажити»"
        )
        hint.setFont(_font("Literata", 12.5))
        hint.setStyleSheet(f"color: {C.TXT_DIM}; background: transparent;")
        hint.setAlignment(Qt.AlignCenter)

        layout.addWidget(icon)
        layout.addWidget(hint)


# ──────────────────────────────────────────────────────────────────────────────
# ReaderView — головний публічний клас
# ──────────────────────────────────────────────────────────────────────────────

class ReaderView(QWidget):
    """
    Ліва панель з переглядачем сторінок манґи.

    Адаптивність:
      - sizeHint/minimumSizeHint задаються через _Scale
      - MangaCanvas автоматично fitInView при resizeEvent
      - ViewerTopBar має фіксовану висоту _Scale.px(40)
      - LoadingOverlay займає весь viewport при завантаженні

    Гарячі клавіші (прив'язані до ReaderView):
      ← / →       — попередня / наступна сторінка
      Ctrl+← / →  — також навігація по сторінках
      F            — fitInView
      0            — zoom 100%
      Ctrl++/−     — zoom in/out
    """

    # ── Сигнали ───────────────────────────────────────────────────────────────
    page_prev_requested = Signal()
    page_next_requested = Signal()
    bubble_clicked      = Signal(int)
    zoom_changed        = Signal(float)

    # ── Константи ─────────────────────────────────────────────────────────────
    _BASE_MIN_W  = 320
    _BASE_PREF_W = 600

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setObjectName("ReaderView")
        self._current_page: int = 0
        self._total_pages: int  = 0
        self._build_ui()
        self._connect_signals()
        self._setup_shortcuts()

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setStyleSheet(
            "#ReaderView {"
            f"  background: {C.CANVAS_BG};"
            "}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Топ-бар
        self._topbar = ViewerTopBar()
        root.addWidget(self._topbar)

        # Контейнер для canvas + empty state + overlay
        self._canvas_container = QWidget()
        self._canvas_container.setStyleSheet(f"background: {C.CANVAS_BG};")
        container_layout = QVBoxLayout(self._canvas_container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(0)

        # Порожній стан
        self._empty = EmptyCanvas()
        container_layout.addWidget(self._empty)

        # MangaScene + Canvas
        self._scene = MangaScene()
        self._canvas = MangaCanvas(self._scene)
        self._canvas.hide()
        container_layout.addWidget(self._canvas)

        # Loading overlay (абсолютно позиційований над container)
        self._loading = LoadingOverlay(self._canvas_container)

        root.addWidget(self._canvas_container, stretch=1)

    def _connect_signals(self) -> None:
        # Topbar → self
        self._topbar.page_prev_requested.connect(self._on_prev)
        self._topbar.page_next_requested.connect(self._on_next)
        self._topbar.zoom_in_requested.connect(self._canvas.zoom_in)
        self._topbar.zoom_out_requested.connect(self._canvas.zoom_out)
        self._topbar.zoom_fit_requested.connect(self._canvas.zoom_fit)
        self._topbar.zoom_reset_requested.connect(self._canvas.zoom_reset)

        # Canvas → self
        self._canvas.zoom_factor_changed.connect(self._on_zoom_changed)
        self._canvas.bubble_clicked.connect(self.bubble_clicked)

    def _setup_shortcuts(self) -> None:
        shortcuts = [
            (QKeySequence(Qt.Key_Left),        self._on_prev),
            (QKeySequence(Qt.Key_Right),       self._on_next),
            (QKeySequence("Ctrl+Left"),        self._on_prev),
            (QKeySequence("Ctrl+Right"),       self._on_next),
            (QKeySequence(Qt.Key_F),           self._canvas.zoom_fit),
            (QKeySequence(Qt.Key_0),           self._canvas.zoom_reset),
            (QKeySequence(Qt.CTRL | Qt.Key_Equal), self._canvas.zoom_in),
            (QKeySequence(Qt.CTRL | Qt.Key_Minus), self._canvas.zoom_out),
        ]
        for seq, slot in shortcuts:
            sc = QShortcut(seq, self)
            sc.activated.connect(slot)

    # ── Слоти ─────────────────────────────────────────────────────────────────

    def _on_prev(self) -> None:
        if self._current_page > 1:
            self.page_prev_requested.emit()

    def _on_next(self) -> None:
        if self._current_page < self._total_pages:
            self.page_next_requested.emit()

    def _on_zoom_changed(self, factor: float) -> None:
        self._topbar.set_zoom_label(factor)
        self.zoom_changed.emit(factor)

    # ── Публічний API ─────────────────────────────────────────────────────────

    def show_page(self, pixmap: QPixmap, index: int, total: int) -> None:
        """
        Показати сторінку.
        index: 1-based номер поточної сторінки
        total: загальна кількість сторінок
        """
        self._current_page = index
        self._total_pages  = total

        self._scene.set_page(pixmap)
        self._canvas.on_new_page()

        self._empty.hide()
        self._canvas.show()
        self._loading.set_visible(False)

        self._topbar.set_page_info(index, total)
        self._topbar.set_zoom_label(self._canvas.current_zoom())

    def show_loading(self, show: bool, text: str = "Завантаження…") -> None:
        """Показати/приховати спінер завантаження."""
        self._loading.set_visible(show, text)
        if show:
            self._loading.setGeometry(self._canvas_container.rect())

    def set_chapter_title(self, title: str) -> None:
        """Оновити підпис у топ-барі (назва манги + розділ)."""
        self._topbar.set_title(title)

    def set_page_index(self, current: int, total: int) -> None:
        """Оновити лічильник сторінок без перезавантаження зображення."""
        self._current_page = current
        self._total_pages  = total
        self._topbar.set_page_info(current, total)

    def clear(self) -> None:
        """Повне очищення: прибрати сторінку, накладки, показати EmptyCanvas."""
        self._scene.clear_page()
        self._canvas.hide()
        self._empty.show()
        self._loading.set_visible(False)
        self._current_page = 0
        self._total_pages  = 0
        self._topbar.set_page_info(0, 0)
        self._topbar.set_title("—")
        self._topbar.set_zoom_label(1.0)

    def set_overlays(self, overlays: list[BubbleOverlay]) -> None:
        """Накласти bbox прямокутники/еліпси бульбашок поверх сторінки."""
        self._scene.set_overlays(overlays)

    def clear_overlays(self) -> None:
        """Видалити всі bbox-накладки."""
        self._scene.clear_overlays()

    def highlight_bubble(self, index: int) -> None:
        """Підсвітити бульбашку (викликається з translation_view)."""
        self._scene.highlight_bubble(index)

    # ── sizeHint ──────────────────────────────────────────────────────────────

    def sizeHint(self) -> QSize:
        _Scale.init()
        return QSize(_Scale.px(self._BASE_PREF_W), 700)

    def minimumSizeHint(self) -> QSize:
        _Scale.init()
        return QSize(_Scale.px(self._BASE_MIN_W), 400)

    # ── resizeEvent — оновити overlay-позицію ────────────────────────────────

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._loading.isVisible():
            self._loading.setGeometry(self._canvas_container.rect())
