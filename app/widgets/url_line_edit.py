"""
url_line_edit.py — Стилізований рядок введення URL

Підклас QLineEdit з:
  - Префікс-іконкою «🔗 URL» (нередагований, з роздільником)
  - Темною темою у стилі мокапу
  - Плавним підсвічуванням рамки при фокусі
  - Кнопкою «✕» для очищення (з'являється коли є текст)
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)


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


class UrlLineEdit(QWidget):
    """
    Складений QWidget, що виглядає як одне поле введення URL.

    Сигнали делегуються від внутрішнього QLineEdit:
      returnPressed  — доступний через .returnPressed
      textChanged    — доступний через .textChanged

    Публічний API:
      text() -> str
      setText(text: str)
      setFocus()
      selectAll()
      setPlaceholderText(text: str)
    """

    def __init__(
        self,
        placeholder: str = "Введіть URL або виберіть папку…",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._build_ui(placeholder)
        self._connect()

    # ── Побудова ──────────────────────────────────────────────────────────────

    def _build_ui(self, placeholder: str) -> None:
        self.setObjectName("UrlLineEditRoot")
        self.setFixedHeight(34)

        # Зовнішня рамка-контейнер
        self._frame = QFrame()
        self._frame.setObjectName("UrlFrame")
        self._frame.setStyleSheet(
            "#UrlFrame {"
            "  background: #1f1b14;"
            "  border: 1px solid #2e2820;"
            "  border-radius: 7px;"
            "}"
            "#UrlFrame:focus-within {"  # не підтримується Qt — маємо обробляти вручну
            "  border-color: #8a5e10;"
            "}"
        )

        frame_layout = QHBoxLayout(self._frame)
        frame_layout.setContentsMargins(0, 0, 6, 0)
        frame_layout.setSpacing(0)

        # Префікс «URL»
        self._prefix = QLabel("URL")
        self._prefix.setObjectName("UrlPrefix")
        self._prefix.setFont(QFont("JetBrains Mono", 10, QFont.Bold))
        self._prefix.setFixedWidth(_Scale.px(48))
        self._prefix.setAlignment(Qt.AlignCenter)
        self._prefix.setStyleSheet(
            "#UrlPrefix {"
            "  background: #252018;"
            "  color: #7a6e58;"
            "  border-right: 1px solid #2e2820;"
            "  border-top-left-radius: 6px;"
            "  border-bottom-left-radius: 6px;"
            "  padding: 0 8px;"
            "}"
        )
        frame_layout.addWidget(self._prefix)

        # Основне поле введення
        self._edit = QLineEdit()
        self._edit.setObjectName("UrlEdit")
        self._edit.setPlaceholderText(placeholder)
        self._edit.setFont(QFont("JetBrains Mono", 12))
        self._edit.setStyleSheet(
            "#UrlEdit {"
            "  background: transparent;"
            "  color: #f0ead8;"
            "  border: none;"
            "  padding: 0 8px;"
            "  selection-background-color: #8a5e1066;"
            "}"
            "#UrlEdit::placeholder { color: #5a5040; }"
        )
        frame_layout.addWidget(self._edit, stretch=1)

        # Кнопка «✕» очищення
        self._btn_clear = QPushButton("✕")
        self._btn_clear.setObjectName("BtnClear")
        self._btn_clear.setCursor(Qt.PointingHandCursor)
        self._btn_clear.setFixedSize(QSize(20, 20))
        self._btn_clear.setFont(QFont("Segoe UI", 9))
        self._btn_clear.setToolTip("Очистити")
        self._btn_clear.setVisible(False)
        self._btn_clear.setStyleSheet(
            "#BtnClear {"
            "  background: transparent;"
            "  color: #5a5040;"
            "  border: none;"
            "  border-radius: 10px;"
            "}"
            "#BtnClear:hover { color: #b0a488; background: #2e2820; }"
        )
        frame_layout.addWidget(self._btn_clear)

        # Зовнішній layout
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._frame)

    # ── З'єднання ────────────────────────────────────────────────────────────

    def _connect(self) -> None:
        self._edit.textChanged.connect(self._on_text_changed)
        self._btn_clear.clicked.connect(self._edit.clear)
        self._edit.focusInEvent = self._on_focus_in
        self._edit.focusOutEvent = self._on_focus_out

    def _on_text_changed(self, text: str) -> None:
        self._btn_clear.setVisible(bool(text))

    def _on_focus_in(self, event) -> None:  # type: ignore[override]
        self._frame.setStyleSheet(
            "#UrlFrame {"
            "  background: #1f1b14;"
            "  border: 1px solid #8a5e10;"
            "  border-radius: 7px;"
            "}"
        )
        QLineEdit.focusInEvent(self._edit, event)

    def _on_focus_out(self, event) -> None:  # type: ignore[override]
        self._frame.setStyleSheet(
            "#UrlFrame {"
            "  background: #1f1b14;"
            "  border: 1px solid #2e2820;"
            "  border-radius: 7px;"
            "}"
        )
        QLineEdit.focusOutEvent(self._edit, event)

    # ── Делегований API до QLineEdit ─────────────────────────────────────────

    @property
    def returnPressed(self):  # noqa: N802
        return self._edit.returnPressed

    @property
    def textChanged(self):
        return self._edit.textChanged

    def text(self) -> str:
        return self._edit.text()

    def setText(self, text: str) -> None:  # noqa: N802
        self._edit.setText(text)

    def setFocus(self) -> None:  # noqa: N802
        self._edit.setFocus()

    def selectAll(self) -> None:  # noqa: N802
        self._edit.selectAll()

    def setPlaceholderText(self, text: str) -> None:  # noqa: N802
        self._edit.setPlaceholderText(text)
