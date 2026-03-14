"""
main_window.py — Головне вікно MangaUA Reader

Збирає у собі:
  ┌────────────────────────────────────────────────────┐
  │  Header  (panels/header.py)                        │
  ├──────────────────────────┬─────────────────────────┤
  │  ReaderView              │  TranslationView         │
  │  (views/reader_view.py)  │  (views/translation_     │
  │                          │   view.py)               │
  ├──────────────────────────┴─────────────────────────┤
  │  Footer  (panels/footer.py)                        │
  └────────────────────────────────────────────────────┘

Відповідальності MainWindow:
  1. Інстанціювати всі дочірні компоненти
  2. Зібрати їх у QVBoxLayout + QSplitter
  3. Відновити/зберегти розмір сплітера та вікна (QSettings)
  4. З'єднати сигнали між компонентами:
       header.url_submitted       → controller.load_chapter
       header.folder_selected     → controller.load_folder
       header.lang_changed        → controller.set_ocr_lang
       header.settings_requested  → _open_settings()
       reader.page_prev_requested → controller.prev_page
       reader.page_next_requested → controller.next_page
       reader.bubble_clicked      → translation.highlight_card
                                  → reader.highlight_bubble
       translation.card_clicked   → reader.highlight_bubble
       translation.translate_requested → controller.translate_block
       translation.vocab_word_clicked  → _on_vocab_word_click()
       controller.page_loaded     → reader.show_page
       controller.page_loaded     → footer.set_page_info
       controller.ocr_done        → translation.populate
       controller.ocr_done        → reader.set_overlays
       controller.loading_changed → reader.show_loading
                                  → header.set_loading
       controller.ocr_state_changed → translation.set_ocr_state
                                    → footer.set_ocr_status
  5. Налаштувати глобальні гарячі клавіші (Ctrl+,)
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.panels.header import Header
from app.panels.footer import Footer
from app.views.reader_view import ReaderView, BubbleOverlay
from app.views.translation_view import TranslationView, TextBlock
from app.dialogs.settings_dialog import SettingsDialog


# ──────────────────────────────────────────────────────────────────────────────
# Заглушка контролера (буде замінена реальним у наступних фазах)
# ──────────────────────────────────────────────────────────────────────────────

class _StubController:
    """
    Тимчасова заглушка контролера.
    Дозволяє запустити та перевірити UI до реалізації OCR/перекладу.
    """

    def __init__(self, window: "MainWindow") -> None:
        self._win = window

    # ── Слоти (будуть замінені реальним контролером) ──────────────────────────

    def load_chapter(self, url: str) -> None:
        self._win.reader.show_loading(True, "Завантаження розділу…")
        self._win.footer.set_source_domain(self._extract_domain(url))
        # Тут буде PageLoaderWorker
        QTimer.singleShot(800, lambda: self._win.reader.show_loading(False))

    def load_folder(self, path: str) -> None:
        self._win.reader.show_loading(True, "Читання папки…")
        self._win.footer.set_source_domain("Локальна папка")
        QTimer.singleShot(500, lambda: self._win.reader.show_loading(False))

    def set_ocr_lang(self, lang: str) -> None:
        self._win.footer.set_lang_direction(lang)

    def prev_page(self) -> None:
        pass  # буде PagerController

    def next_page(self) -> None:
        pass

    def translate_block(self, index: int) -> None:
        pass  # буде TranslationWorker

    @staticmethod
    def _extract_domain(url: str) -> str:
        try:
            from urllib.parse import urlparse
            return urlparse(url).netloc or url
        except Exception:
            return url


# ──────────────────────────────────────────────────────────────────────────────
# MainWindow
# ──────────────────────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    """
    Головне вікно застосунку.

    Параметри QSettings:
      org  = "MangaUA"
      app  = "Reader"
      keys:
        geometry       — позиція та розмір вікна
        splitter_state — стан QSplitter (ширини панелей)
    """

    _SETTINGS_ORG = "MangaUA"
    _SETTINGS_APP = "Reader"

    def __init__(self) -> None:
        super().__init__()
        self._init_window()
        self._build_ui()
        self._init_controller()
        self._connect_signals()
        self._setup_shortcuts()
        self._restore_state()

    # ── Налаштування вікна ────────────────────────────────────────────────────

    def _init_window(self) -> None:
        self.setWindowTitle("MangaUA Reader")
        self.setMinimumSize(QSize(860, 540))
        self.resize(QSize(1280, 800))

        # Центрувати при першому запуску
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(
                (geo.width()  - self.width())  // 2,
                (geo.height() - self.height()) // 2,
            )

    # ── Побудова UI ───────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        # Центральний QWidget (QMainWindow вимагає його)
        central = QWidget()
        central.setObjectName("CentralWidget")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ────────────────────────────────────────────────────────────
        self.header = Header()
        root.addWidget(self.header)

        # ── QSplitter (Reader | Translation) ─────────────────────────────────
        self._splitter = QSplitter(Qt.Horizontal)
        self._splitter.setObjectName("MainSplitter")
        self._splitter.setHandleWidth(2)
        self._splitter.setStyleSheet(
            "#MainSplitter::handle {"
            "  background: #2e2820;"
            "}"
            "#MainSplitter::handle:hover {"
            "  background: #8a5e10;"
            "}"
        )

        self.reader = ReaderView()
        self.translation = TranslationView()

        self._splitter.addWidget(self.reader)
        self._splitter.addWidget(self.translation)

        # Початкове відношення ширин (Reader : Translation ≈ 62% : 38%)
        self._splitter.setStretchFactor(0, 62)
        self._splitter.setStretchFactor(1, 38)

        root.addWidget(self._splitter, stretch=1)

        # ── Footer ────────────────────────────────────────────────────────────
        self.footer = Footer()
        root.addWidget(self.footer)

        # Stateбар Qt (прихований — використовуємо власний Footer)
        self.setStatusBar(None)

    # ── Контролер ─────────────────────────────────────────────────────────────

    def _init_controller(self) -> None:
        self._controller = _StubController(self)

    # ── З'єднання сигналів ────────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        h = self.header
        r = self.reader
        t = self.translation
        f = self.footer
        c = self._controller

        # Header → Controller
        h.url_submitted.connect(c.load_chapter)
        h.lang_changed.connect(c.set_ocr_lang)
        h.settings_requested.connect(self._open_settings)

        # Reader ↔ Translation (двобічна синхронізація)
        r.bubble_clicked.connect(t.highlight_card)
        r.bubble_clicked.connect(r.highlight_bubble)
        t.card_clicked.connect(r.highlight_bubble)
        t.card_clicked.connect(r.highlight_bubble)

        # Translation → Controller
        t.translate_requested.connect(c.translate_block)

        # Translation vocab
        t.vocab_word_clicked.connect(self._on_vocab_word_clicked)

        # Reader → Footer
        r.page_prev_requested.connect(c.prev_page)
        r.page_next_requested.connect(c.next_page)
        r.zoom_changed.connect(self._on_zoom_changed)

        # Копіювання тексту з картки
        t.copy_triggered.connect(self._on_copy_block)

    # ── Гарячі клавіші ────────────────────────────────────────────────────────

    def _setup_shortcuts(self) -> None:
        pairs = [
            # Ctrl+, → налаштування
            (QKeySequence("Ctrl+,"), self._open_settings),
            # Ctrl+L → фокус URL (обробляється в Header, але залишаємо резервний)
            (QKeySequence("Ctrl+L"), lambda: self.header.url_edit.setFocus()),
            # ↑/↓ → навігація між картками (коли фокус не в QLineEdit)
            (QKeySequence(Qt.Key_Up),   lambda: self.translation.navigate_cards(-1)),
            (QKeySequence(Qt.Key_Down), lambda: self.translation.navigate_cards(1)),
        ]
        for seq, slot in pairs:
            sc = QShortcut(seq, self)
            sc.setContext(Qt.ApplicationShortcut)
            sc.activated.connect(slot)

    # ── Слоти (внутрішні) ─────────────────────────────────────────────────────

    def _open_settings(self) -> None:
        """Відкрити діалог налаштувань."""
        dlg = SettingsDialog(self)
        dlg.exec()

    def _on_vocab_word_clicked(self, src: str, ua: str) -> None:
        """При кліку на слово у словнику — копіювати обидва варіанти у буфер."""
        clipboard = QApplication.clipboard()
        clipboard.setText(f"{src} → {ua}")
        self.footer.set_source_domain(f"Скопійовано: {src} → {ua}")
        # Через 3с повернути назад домен
        QTimer.singleShot(3000, self._restore_domain_label)

    def _restore_domain_label(self) -> None:
        url = self.header.current_url()
        try:
            from urllib.parse import urlparse
            domain = urlparse(url).netloc or url
        except Exception:
            domain = url
        self.footer.set_source_domain(domain)

    def _on_zoom_changed(self, factor: float) -> None:
        # Можна оновити footer або індикатор тут
        pass

    def _on_copy_block(self, index: int) -> None:
        """Копіювати оригінальний текст картки у буфер."""
        # Буде реалізовано через controller коли матимемо доступ до TextBlock
        pass

    # ── QSettings (зберігання стану) ──────────────────────────────────────────

    def _restore_state(self) -> None:
        settings = QSettings(self._SETTINGS_ORG, self._SETTINGS_APP)

        # Примусове застосування 50% розміру екрану та центрування
        screen = QApplication.primaryScreen()
        if screen:
            geom = screen.availableGeometry()
            w = int(geom.width() * 0.5)
            h = int(geom.height() * 0.5)
            x = geom.x() + (geom.width() - w) // 2
            y = geom.y() + (geom.height() - h) // 2
            self.setGeometry(x, y, w, h)
        else:
            self.resize(1024, 768)

        splitter_state: QByteArray = settings.value("splitter_state", QByteArray())
        if not splitter_state.isEmpty():
            self._splitter.restoreState(splitter_state)

        # Відновити мову OCR
        lang: str = settings.value("ocr_lang", "kr")
        self.header.lang_toggle.set_lang(lang)
        self.footer.set_lang_direction(lang)

        # Відновити URL
        last_url: str = settings.value("last_url", "")
        if last_url:
            self.header.set_url(last_url)

    def _save_state(self) -> None:
        settings = QSettings(self._SETTINGS_ORG, self._SETTINGS_APP)
        # geometry settings are intentionally ignored for restore now,
        # but could still be saved if you wanted it later. We just comment out its save.
        # settings.setValue("geometry",       self.saveGeometry())
        settings.setValue("splitter_state", self._splitter.saveState())
        settings.setValue("ocr_lang",       self.header.current_lang())
        settings.setValue("last_url",       self.header.current_url())

    def closeEvent(self, event: QCloseEvent) -> None:
        self._save_state()
        super().closeEvent(event)

    # ── Публічний API (для контролера) ────────────────────────────────────────

    def on_chapter_loaded(
        self,
        title: str,
        total_pages: int,
    ) -> None:
        """
        Викликається контролером після успішного завантаження розділу.
        Оновлює заголовок і лічильник сторінок.
        """
        self.reader.set_chapter_title(title)
        self.reader.set_page_index(1, total_pages)
        self.footer.set_page_info(1, total_pages)
        self.footer.set_bubble_count(0)

    def on_page_ready(self, pixmap, page_index: int, total: int) -> None:
        """Викликається контролером коли зображення сторінки завантажено."""
        self.reader.show_page(pixmap, page_index, total)
        self.footer.set_page_info(page_index, total)

    def on_ocr_done(self, blocks: list[TextBlock]) -> None:
        """Викликається контролером після завершення OCR."""
        self.translation.populate(blocks)
        self.footer.set_bubble_count(len(blocks))
        self.footer.set_ocr_status("ready")

        # Будуємо накладки для reader
        overlays = [
            BubbleOverlay(
                index=b.index,
                bbox=b.bbox,
                label=f"#{b.index + 1}",
                ellipse=(b.kind == "dialog"),
            )
            for b in blocks
        ]
        self.reader.set_overlays(overlays)
