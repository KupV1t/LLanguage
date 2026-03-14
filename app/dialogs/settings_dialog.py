"""
settings_dialog.py — Вікно налаштувань

Дозволяє налаштувати API ключі для різних систем перекладу (DeepL, Gemini, Local)
і перевірити їхню працездатність безпосередньо з інтерфейсу.
Система працює асинхронно через QNetworkAccessManager, тому UI не зависає.
"""

from __future__ import annotations

import json
import math
from typing import Callable, Optional

from PySide6.QtCore import (
    QByteArray,
    QSettings,
    QSize,
    Qt,
    QUrl,
)
from PySide6.QtGui import QFont, QIcon
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


# ──────────────────────────────────────────────────────────────────────────────
# Спільні утиліти: Масштабування та Кольори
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


class C:
    WARM_DARK = "#1c1814"
    PANEL_BG  = "#17140f"
    CARD_BG   = "#1f1b14"
    CARD_2    = "#252018"
    BORDER    = "#2e2820"
    AMBER     = "#e8a020"
    AMBER_DIM = "#8a5e10"
    TXT_MAIN  = "#f0ead8"
    TXT_MID   = "#b0a488"
    TXT_DIM   = "#7a6e58"
    GREEN     = "#5ec890"
    RED       = "#c8342a"


def _font(family: str, size_pt: float, weight: int = QFont.Normal) -> QFont:
    f = QFont(family, math.ceil(_Scale.pt(size_pt)))
    f.setWeight(weight)
    return f


def _label(text: str, color: str, size: float, bold: bool = False) -> QLabel:
    lbl = QLabel(text)
    w = QFont.Bold if bold else QFont.Normal
    lbl.setFont(_font("Syne" if bold else "Literata", size, w))
    lbl.setStyleSheet(f"color: {color}; background: transparent;")
    return lbl


class StyledLineEdit(QLineEdit):
    """Кастомне текстове поле."""
    def __init__(self, placeholder: str = "", password: bool = False) -> None:
        super().__init__()
        _Scale.init()
        self.setPlaceholderText(placeholder)
        if password:
            self.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        
        p = _Scale.px(8)
        self.setStyleSheet(
            "QLineEdit {"
            f"  background: {C.CARD_BG};"
            f"  color: {C.TXT_MAIN};"
            f"  border: 1px solid {C.BORDER};"
            f"  border-radius: {_Scale.px(6)}px;"
            f"  padding: {p}px;"
            f"  font-family: 'JetBrains Mono';"
            f"  font-size: {math.ceil(_Scale.pt(10.5))}pt;"
            "}"
            f"QLineEdit:focus {{ border: 1px solid {C.AMBER_DIM}; }}"
        )


class PrimaryButton(QPushButton):
    """Головна кнопка (збереження)."""
    def __init__(self, text: str) -> None:
        super().__init__(text)
        _Scale.init()
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(_font("Syne", 10.5, QFont.Bold))
        self.setFixedHeight(_Scale.px(36))
        self.setStyleSheet(
            "QPushButton {"
            f"  background: {C.AMBER}; color: {C.WARM_DARK};"
            f"  border: none; border-radius: {_Scale.px(6)}px;"
            f"  padding: 0 {_Scale.px(20)}px;"
            "}"
            f"QPushButton:hover {{ background: #f0b040; }}"
            f"QPushButton:pressed {{ background: {C.AMBER_DIM}; }}"
        )


class SecondaryButton(QPushButton):
    """Кнопка другорядної дії (скасувати, перевірити)."""
    def __init__(self, text: str) -> None:
        super().__init__(text)
        _Scale.init()
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(_font("Syne", 10.5))
        self.setFixedHeight(_Scale.px(36))
        self.setStyleSheet(
            "QPushButton {"
            f"  background: {C.CARD_BG}; color: {C.TXT_MAIN};"
            f"  border: 1px solid {C.BORDER}; border-radius: {_Scale.px(6)}px;"
            f"  padding: 0 {_Scale.px(16)}px;"
            "}"
            f"QPushButton:hover {{ background: {C.BORDER}; border-color: {C.AMBER_DIM}; }}"
            f"QPushButton:pressed {{ background: {C.PANEL_BG}; }}"
            f"QPushButton:disabled {{ color: {C.TXT_DIM}; border-color: {C.PANEL_BG}; }}"
        )


# ──────────────────────────────────────────────────────────────────────────────
# Перевірка API (Асинхронно)
# ──────────────────────────────────────────────────────────────────────────────

class ApiValidator(QWidget):
    """Віджет для перевірки API. Відправляє тестовий запит."""
    
    def __init__(self, qnam: QNetworkAccessManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._qnam = qnam
        self._reply: Optional[QNetworkReply] = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        row = QHBoxLayout()
        self.btn_check = SecondaryButton("✓ Перевірити підключення")
        self.btn_check.clicked.connect(self._run_check)
        
        self.lbl_status = _label("Введіть ключ для перевірки", C.TXT_DIM, 10.0)
        self.lbl_status.setWordWrap(True)
        
        row.addWidget(self.btn_check)
        row.addWidget(self.lbl_status, stretch=1)
        
        layout.addLayout(row)
        
        # Функція генерації QNetworkRequest передається ззовні
        self.build_request_cb: Optional[Callable[[], tuple[QNetworkRequest, QByteArray]]] = None
        # Парсер успішності з результату
        self.parse_reply_cb: Optional[Callable[[QByteArray, int], tuple[bool, str]]] = None

    def _run_check(self) -> None:
        if not self.build_request_cb or not self.parse_reply_cb:
            return
            
        req, data = self.build_request_cb()
        if req.url().isEmpty():
            self._set_status("Помилка: Не вказано ключ або URL", C.RED)
            return

        self._set_status("Перевірка...", C.AMBER)
        self.btn_check.setEnabled(False)
        
        if self._reply:
            self._reply.abort()
            self._reply.deleteLater()
            
        if data.isEmpty():
            self._reply = self._qnam.get(req)
        else:
            self._reply = self._qnam.post(req, data)
            
        self._reply.finished.connect(self._on_finished)

    def _on_finished(self) -> None:
        if not self._reply:
            return
            
        self.btn_check.setEnabled(True)
        
        status_code = self._reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
        err = self._reply.error()
        content = self._reply.readAll()
        
        if err != QNetworkReply.NoError:
            err_msg = self._reply.errorString()
            self._set_status(f"Помилка з'єднання: {err_msg}", C.RED)
        else:
            if self.parse_reply_cb:
                success, msg = self.parse_reply_cb(content, status_code)
                color = C.GREEN if success else C.RED
                self._set_status(msg, color)
            else:
                self._set_status("Підключення успішне", C.GREEN)
                
        self._reply.deleteLater()
        self._reply = None

    def _set_status(self, text: str, color: str) -> None:
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(f"color: {color}; background: transparent;")


# ──────────────────────────────────────────────────────────────────────────────
# Сторінки налаштувань Перекладу (DeepL, Gemini, Local)
# ──────────────────────────────────────────────────────────────────────────────

class DeeplSettings(QWidget):
    def __init__(self, qnam: QNetworkAccessManager) -> None:
        super().__init__()
        _Scale.init()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_Scale.px(10))
        
        layout.addWidget(_label("Тип акаунту DeepL:", C.TXT_MAIN, 11.0, bold=True))
        self.cb_pro = QCheckBox("DeepL Pro (api.deepl.com замість api-free)")
        self.cb_pro.setStyleSheet(f"color: {C.TXT_MID}; font-family: 'Syne';")
        layout.addWidget(self.cb_pro)
        
        layout.addSpacing(_Scale.px(10))
        layout.addWidget(_label("API Ключ (Auth Key):", C.TXT_MAIN, 11.0, bold=True))
        self.line_key = StyledLineEdit("Введіть ключ, наприклад: xxxxxxxx-xxxx-...>fx", password=True)
        layout.addWidget(self.line_key)
        
        layout.addSpacing(_Scale.px(15))
        self.validator = ApiValidator(qnam)
        self.validator.build_request_cb = self._build_req
        self.validator.parse_reply_cb = self._parse_reply
        layout.addWidget(self.validator)
        layout.addStretch(1)

    def _build_req(self) -> tuple[QNetworkRequest, QByteArray]:
        key = self.line_key.text().strip()
        if not key:
            return QNetworkRequest(), QByteArray()
        
        domain = "api.deepl.com" if self.cb_pro.isChecked() else "api-free.deepl.com"
        url = QUrl(f"https://{domain}/v2/translate")
        req = QNetworkRequest(url)
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        req.setRawHeader(b"Authorization", f"DeepL-Auth-Key {key}".encode("utf-8"))
        
        # Відправляємо тестове слово "Hello"
        payload = {
            "text": ["Hello"],
            "target_lang": "UK"
        }
        data = QByteArray(json.dumps(payload).encode("utf-8"))
        return req, data

    def _parse_reply(self, content: QByteArray, code: int) -> tuple[bool, str]:
        if code in (200, 201):
            try:
                j = json.loads(content.data().decode("utf-8"))
                res = j.get("translations", [{}])[0].get("text", "")
                return True, f"Успіх! Переклад: Hello → {res}"
            except Exception:
                return True, "Успіх! API ключ дійсний."
        elif code == 403:
            return False, "Помилка 403: Неправильний API ключ."
        elif code == 456:
            return False, "Помилка 456: Ліміт символів вичерпано."
        else:
            return False, f"Помилка {code}."


class GeminiSettings(QWidget):
    def __init__(self, qnam: QNetworkAccessManager) -> None:
        super().__init__()
        _Scale.init()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_Scale.px(10))
        
        layout.addWidget(_label("Модель Gemini:", C.TXT_MAIN, 11.0, bold=True))
        self.combo_model = QComboBox()
        self.combo_model.addItems(["gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.0-flash"])
        self.combo_model.setStyleSheet(f"background: {C.CARD_BG}; color: {C.TXT_MAIN}; padding: {_Scale.px(5)}px;")
        layout.addWidget(self.combo_model)
        
        layout.addSpacing(_Scale.px(10))
        layout.addWidget(_label("API Ключ (Google AI Studio):", C.TXT_MAIN, 11.0, bold=True))
        self.line_key = StyledLineEdit("AIzaSy...", password=True)
        layout.addWidget(self.line_key)
        
        layout.addSpacing(_Scale.px(15))
        self.validator = ApiValidator(qnam)
        self.validator.build_request_cb = self._build_req
        self.validator.parse_reply_cb = self._parse_reply
        layout.addWidget(self.validator)
        layout.addStretch(1)

    def _build_req(self) -> tuple[QNetworkRequest, QByteArray]:
        key = self.line_key.text().strip()
        model = self.combo_model.currentText()
        if not key:
            return QNetworkRequest(), QByteArray()
        
        url = QUrl(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}")
        req = QNetworkRequest(url)
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        
        payload = {
            "contents": [{"parts": [{"text": "Translate the word 'Hello' to Ukrainian. Return only the translated word."}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 10}
        }
        data = QByteArray(json.dumps(payload).encode("utf-8"))
        return req, data

    def _parse_reply(self, content: QByteArray, code: int) -> tuple[bool, str]:
        if code == 200:
            try:
                j = json.loads(content.data().decode("utf-8"))
                text = j["candidates"][0]["content"]["parts"][0]["text"].strip()
                return True, f"Успіх! Переклад: Hello → {text}"
            except Exception:
                return True, "Успіх! Ключ дійсний."
        elif code == 400:
            return False, "Помилка 400: Невірний запит або ключ."
        else:
            return False, f"Помилка сервісу (Код {code})."


class FreeSettings(QWidget):
    def __init__(self, qnam: QNetworkAccessManager) -> None:
        super().__init__()
        _Scale.init()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_Scale.px(10))
        
        desc = _label(
            "Безкоштовний переклад через Google Translate.\n"
            "Не потребує жодних API ключів, використовує відкритий endpoint (як плагіни для браузера). "
            "Може мати ліміти при дуже інтенсивному використанні, але ідеально підходить для старту.\n"
            "Потребує активного з'єднання з Інтернетом.", 
            C.TXT_DIM, 10.5
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)
        
        layout.addSpacing(_Scale.px(15))
        self.validator = ApiValidator(qnam)
        self.validator.btn_check.setText("✓ Перевірити підключення")
        self.validator.build_request_cb = self._build_req
        self.validator.parse_reply_cb = self._parse_reply
        layout.addWidget(self.validator)
        layout.addStretch(1)

    def _build_req(self) -> tuple[QNetworkRequest, QByteArray]:
        # Неофіційний endpoint Google Translate (client=gtx)
        url = QUrl("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=uk&dt=t&q=Hello")
        req = QNetworkRequest(url)
        return req, QByteArray()

    def _parse_reply(self, content: QByteArray, code: int) -> tuple[bool, str]:
        if code == 200:
            try:
                j = json.loads(content.data().decode("utf-8"))
                res = j[0][0][0]
                return True, f"Успіх! Зв'язок є. Переклад: Hello → {res}"
            except Exception:
                return True, "Підключення до Google Translate успішне!"
        else:
            return False, f"Недоступно (Код {code}). Перевірте інтернет або змініть IP."


# ──────────────────────────────────────────────────────────────────────────────
# Головне вікно налаштувань
# ──────────────────────────────────────────────────────────────────────────────

class SettingsDialog(QDialog):
    """
    Вікно налаштувань програми.
    Має бічне меню (вкладки) і панель з опціями.
    """
    
    _SETTINGS_ORG = "MangaUA"
    _SETTINGS_APP = "Reader"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        _Scale.init()
        self.setWindowTitle("Налаштування")
        self.resize(_Scale.px(700), _Scale.px(500))
        self.setStyleSheet(f"background: {C.WARM_DARK};")
        
        self._qnam = QNetworkAccessManager(self)
        self._build_ui()
        self._load_config()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        
        # ── Ліве меню (QListWidget) ───────────────────────────────────────────
        self.sidebar = QListWidget()
        self.sidebar.setFixedWidth(_Scale.px(200))
        self.sidebar.setStyleSheet(
            "QListWidget {"
            f"  background: {C.PANEL_BG};"
            f"  border-right: 1px solid {C.BORDER};"
            "   border-top: none; border-bottom: none; border-left: none;"
            "   outline: none;"
            "}"
            "QListWidget::item {"
            f"  color: {C.TXT_DIM};"
            f"  padding: {_Scale.px(12)}px {_Scale.px(16)}px;"
            f"  font-family: 'Syne'; font-size: {math.ceil(_Scale.pt(11.5))}pt;"
            "}"
            "QListWidget::item:hover {"
            f"  color: {C.TXT_MAIN}; background: {C.CARD_BG};"
            "}"
            "QListWidget::item:selected {"
            f"  color: {C.AMBER}; background: {C.CARD_2};"
            f"  border-left: {_Scale.px(4)}px solid {C.AMBER};"
            "}"
        )
        
        items = ["Переклад", "OCR (Розпізнавання)", "Загальні"]
        for txt in items:
            it = QListWidgetItem(txt)
            self.sidebar.addItem(it)
            
        self.sidebar.currentRowChanged.connect(self._on_tab_changed)
        root.addWidget(self.sidebar)
        
        # ── Права панель (QStackedWidget) ─────────────────────────────────────
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        p = _Scale.px(24)
        right_layout.setContentsMargins(p, p, p, p)
        right_layout.setSpacing(_Scale.px(20))
        
        self.stack = QStackedWidget()
        
        # 1. Вкладка "Переклад"
        self._build_translation_tab()
        
        # 2. Вкладка "OCR" (Заглушка)
        page_ocr = QWidget()
        l_ocr = QVBoxLayout(page_ocr)
        l_ocr.addWidget(_label("Налаштування PaddleOCR з'являться тут", C.TXT_DIM, 12.0))
        l_ocr.addStretch(1)
        self.stack.addWidget(page_ocr)
        
        # 3. Вкладка "Загальні" (Заглушка)
        page_gen = QWidget()
        l_gen = QVBoxLayout(page_gen)
        l_gen.addWidget(_label("Загальні налаштування інтерфейсу", C.TXT_DIM, 12.0))
        l_gen.addStretch(1)
        self.stack.addWidget(page_gen)
        
        right_layout.addWidget(self.stack, stretch=1)
        
        # Нижній ряд кнопок (Зберегти / Скасувати)
        btn_layout = QHBoxLayout()
        btn_layout.addStretch(1)
        
        btn_cancel = SecondaryButton("Скасувати")
        btn_cancel.clicked.connect(self.reject)
        
        btn_save = PrimaryButton("Зберегти")
        btn_save.clicked.connect(self._save_config)
        
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_save)
        
        right_layout.addLayout(btn_layout)
        
        root.addWidget(right_panel, stretch=1)
        
        # Ініціалізація
        self.sidebar.setCurrentRow(0)

    def _build_translation_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_Scale.px(15))
        
        title = _label("Cистема перекладу", C.TXT_MAIN, 16.0, bold=True)
        layout.addWidget(title)
        
        # Вибір рушія
        layout.addWidget(_label("Оберіть сервіс для перекладу:", C.TXT_DIM, 11.0))
        self.combo_engine = QComboBox()
        self.combo_engine.addItems(["DeepL", "Google Gemini", "Безкоштовний (Google Translate)"])
        self.combo_engine.setStyleSheet(
            f"background: {C.CARD_BG}; color: {C.TXT_MAIN};"
            f"border: 1px solid {C.BORDER}; border-radius: 4px;"
            f"padding: {_Scale.px(6)}px; font-family: 'Syne'; font-size: {math.ceil(_Scale.pt(11.0))}pt;"
        )
        self.combo_engine.currentIndexChanged.connect(self._on_engine_changed)
        layout.addWidget(self.combo_engine)
        
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"border-bottom: 1px solid {C.BORDER};")
        layout.addWidget(line)
        
        # Конфіги рушіїв
        self.engine_stack = QStackedWidget()
        self.page_deepl = DeeplSettings(self._qnam)
        self.page_gemini = GeminiSettings(self._qnam)
        self.page_free = FreeSettings(self._qnam)
        
        self.engine_stack.addWidget(self.page_deepl)
        self.engine_stack.addWidget(self.page_gemini)
        self.engine_stack.addWidget(self.page_free)
        
        layout.addWidget(self.engine_stack, stretch=1)
        self.stack.addWidget(page)

    def _on_tab_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        
    def _on_engine_changed(self, index: int) -> None:
        self.engine_stack.setCurrentIndex(index)

    # ── Завантаження / Збереження ─────────────────────────────────────────────

    def _load_config(self) -> None:
        sett = QSettings(self._SETTINGS_ORG, self._SETTINGS_APP)
        
        # Рушій
        engine = str(sett.value("translation/engine", "deepl")).lower()
        if engine == "gemini":
            self.combo_engine.setCurrentIndex(1)
        elif engine == "free":
            self.combo_engine.setCurrentIndex(2)
        else:
            self.combo_engine.setCurrentIndex(0)
            
        # DeepL
        self.page_deepl.line_key.setText(str(sett.value("translation/deepl_key", "")))
        self.page_deepl.cb_pro.setChecked(sett.value("translation/deepl_pro", False, type=bool))
        
        # Gemini
        self.page_gemini.line_key.setText(str(sett.value("translation/gemini_key", "")))
        gem_mod = str(sett.value("translation/gemini_model", "gemini-1.5-flash"))
        idx = self.page_gemini.combo_model.findText(gem_mod)
        if idx >= 0:
            self.page_gemini.combo_model.setCurrentIndex(idx)
            
        # Free - налаштувань немає, просто зберігаємо вибір.

    def _save_config(self) -> None:
        sett = QSettings(self._SETTINGS_ORG, self._SETTINGS_APP)
        
        idx = self.combo_engine.currentIndex()
        engine_str = ["deepl", "gemini", "free"][idx]
        sett.setValue("translation/engine", engine_str)
        
        sett.setValue("translation/deepl_key", self.page_deepl.line_key.text().strip())
        sett.setValue("translation/deepl_pro", self.page_deepl.cb_pro.isChecked())
        
        sett.setValue("translation/gemini_key", self.page_gemini.line_key.text().strip())
        sett.setValue("translation/gemini_model", self.page_gemini.combo_model.currentText())
        
        self.accept()
