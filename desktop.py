"""Magic Svet® Lab — Desktop Edition."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import desktop_core as core

if len(sys.argv) > 1 and sys.argv[1] == "--wb-cards":
    import wb_cards

    bundled = core.bundled_ffmpeg_directory()
    if bundled:
        os.environ["PATH"] = str(bundled) + os.pathsep + os.environ.get("PATH", "")
    sys.exit(wb_cards.main(sys.argv[2:]))

if len(sys.argv) > 1 and sys.argv[1] == "--console-engine":
    import lab
    bundled = core.bundled_ffmpeg_directory()
    if bundled:
        os.environ["PATH"] = str(bundled) + os.pathsep + os.environ.get("PATH", "")
    sys.argv.pop(1)
    try:
        lab.main()
    except Exception as exc:
        print("Ошибка:", exc, file=sys.stderr)
        sys.exit(1)
    sys.exit(0)

if len(sys.argv) == 4 and sys.argv[1] == "--worker":
    import desktop_worker
    bundled = core.bundled_ffmpeg_directory()
    if bundled:
        os.environ["PATH"] = str(bundled) + os.pathsep + os.environ.get("PATH", "")
    try:
        desktop_worker.main(sys.argv[2], sys.argv[3])
    except Exception as exc:
        desktop_worker.event(error=str(exc) or type(exc).__name__)
        sys.exit(1)
    sys.exit(0)

from PySide6.QtCore import QByteArray, QLibraryInfo, QLockFile, QPointF, QProcess, QProcessEnvironment, Qt, QTimer, QTranslator, QUrl
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut, QTextDocument
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStyle, QStyleOptionButton, QTabWidget, QTableWidget, QTableWidgetItem, QTextBrowser,
    QVBoxLayout, QWidget,
)

from desktop_chat import ChatClient
import desktop_models as models

STYLE = """
QWidget { background:#191b1e; color:#e9e5df; font-family:'Segoe UI'; font-size:15px; }
QMainWindow, QSplitter { background:#141619; }
QFrame#panel, QTabWidget::pane { background:#202327; border:1px solid #30343a; border-radius:10px; }
QLabel#brand { color:#d4b980; font-size:22px; font-weight:600; }
QLabel#subtitle { color:#9e9c96; font-size:13px; }
QLabel#section { color:#d4b980; font-weight:600; font-size:15px; }
QLabel#workflowTitle { color:#e3c58a; font-size:16px; font-weight:600; }
QFrame#workflow { background:#202327; border:1px solid #554b36; border-radius:9px; }
QFrame#workflow QLabel { background:transparent; }
QPushButton { background:#2b2e33; border:1px solid #42454a; padding:8px 12px; border-radius:6px; }
QPushButton:hover { background:#393b40; border-color:#b49a65; }
QPushButton:disabled { color:#727476; border-color:#303338; }
QPushButton#primary { background:#d2b477; color:#1d1e20; border:0; font-weight:600; }
QPushButton#primary:disabled { background:#554a36; color:#a8a29a; }
QListWidget, QTableWidget, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextBrowser {
    background:#202327; border:1px solid #34373b; border-radius:6px; padding:5px; selection-background-color:#584e37; }
QHeaderView, QTableCornerButton::section { background:#272a2f; border:0; }
QHeaderView::section { background:#272a2f; color:#c2b9a7; padding:6px; border:0; }
QTableWidget { gridline-color:#24272b; }
QTabBar::tab { padding:9px 12px; background:#202327; color:#aaa9a4; }
QTabBar::tab:selected { color:#e3c58a; border-bottom:2px solid #c3a66e; }
QProgressBar { background:#26292c; border:0; border-radius:5px; text-align:center; }
QProgressBar::chunk { background:#a88e59; border-radius:5px; }
QSplitter::handle { background:#15171a; }
QScrollBar:vertical { background:#202327; width:10px; margin:0; border:0; }
QScrollBar:horizontal { background:#202327; height:10px; margin:0; border:0; }
QScrollBar::handle:vertical { background:#55585c; min-height:24px; border-radius:4px; }
QScrollBar::handle:horizontal { background:#55585c; min-width:24px; border-radius:4px; }
QScrollBar::add-page, QScrollBar::sub-page { background:#202327; border:0; }
QScrollBar::add-line, QScrollBar::sub-line { height:0; width:0; border:0; background:none; }
QCheckBox { spacing:9px; padding:3px 0; }
QCheckBox::indicator { width:19px; height:19px; border:1px solid #827b6c; border-radius:4px; background:#242629; }
QCheckBox::indicator:hover { border-color:#d2b477; }
QCheckBox::indicator:checked { background:#d2b477; border-color:#d2b477; }
QCheckBox::indicator:disabled { background:#34363a; border-color:#55585c; }
"""


def scaled_style(percent):
    return re.sub(r"(\d+)px", lambda match: f"{max(1, round(int(match[1]) * percent / 100))}px", STYLE)


def scaled_pixels(value, percent):
    return max(1, round(value * percent / 100))


def dark_title_bar(window):
    if os.name != "nt" or QApplication.platformName() != "windows":
        return
    try:
        import ctypes
        from ctypes import wintypes
        flag = ctypes.c_int(1)
        apply = ctypes.windll.dwmapi.DwmSetWindowAttribute
        apply.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        for attribute in (20, 19):
            if apply(int(window.winId()), attribute, ctypes.byref(flag), ctypes.sizeof(flag)) == 0:
                break
    except (OSError, AttributeError, TypeError):
        pass


def button(title, callback, primary=False):
    widget = QPushButton(title)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(callback)
    return widget


def section(text):
    label = QLabel(text)
    label.setObjectName("section")
    return label


class SafeBrowser(QTextBrowser):
    def loadResource(self, kind, name):
        return None


class FramePreview(QLabel):
    def __init__(self):
        super().__init__("Нет кадра")
        self.source = QPixmap()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_source(self, image):
        self.source = image
        if image.isNull():
            self.clear()
            self.setText("Нет кадра")
        else:
            self.fit_image()

    def fit_image(self):
        if not self.source.isNull():
            self.setPixmap(self.source.scaled(max(1, self.width() - 8), max(1, self.height()),
                                              Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_image()


class CheckBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#252321" if self.isEnabled() else "#a39b8d"), 2.3,
                   Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        left, top, width, height = rect.x(), rect.y(), rect.width(), rect.height()
        start = QPointF(left + width * .23, top + height * .51)
        middle = QPointF(left + width * .43, top + height * .70)
        end = QPointF(left + width * .78, top + height * .30)
        painter.drawLine(start, middle)
        painter.drawLine(middle, end)
        painter.end()


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки")
        screen = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry()
        percent = getattr(parent, "interface_scale", 100)
        self.resize(min(scaled_pixels(690, percent), int(screen.width() * .9)),
                    min(scaled_pixels(500, percent), int(screen.height() * .9)))
        self.value = dict(settings)
        self.catalog = QNetworkAccessManager(self)
        self.catalog_reply = None
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        form = QFormLayout(container)
        scroll.setWidget(container)
        outer.addWidget(scroll)
        self.inputs = {}
        for field, label in (("projects", "Папка проектов"), ("results", "Папка копий результатов")):
            edit = QLineEdit(settings[field])
            row = QHBoxLayout()
            row.addWidget(edit)
            row.addWidget(button("Выбрать…", lambda _, e=edit: self.choose(e)))
            form.addRow(label, row)
            self.inputs[field] = edit
        self.inputs["endpoint"] = QLineEdit(settings["endpoint"])
        self.inputs["endpoint"].setToolTip("Для ProxyAPI оставьте этот адрес без изменений.")
        form.addRow("Адрес API", self.inputs["endpoint"])
        self.model = QComboBox()
        self.set_models(models.PRESETS, settings["model"])
        form.addRow("Модель для чата", self.model)
        actions = QHBoxLayout()
        self.model_refresh = button("Обновить список моделей", self.fetch_models)
        actions.addWidget(self.model_refresh)
        actions.addWidget(button("Другая модель…", self.custom_model))
        form.addRow(actions)
        self.model_status = QLabel("Обновить каталог можно с ключом API.")
        self.model_status.setWordWrap(True)
        self.model_status.setObjectName("subtitle")
        form.addRow(self.model_status)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Оставьте пустым, если ключ уже сохранён")
        form.addRow("API-ключ", self.key)
        self.scale = QComboBox()
        for percent in core.UI_SCALES:
            self.scale.addItem("Автоматически" if not percent else f"{percent}%", percent)
        self.scale.setCurrentIndex(self.scale.findData(core.ui_scale(settings.get("ui_scale"))))
        form.addRow("Масштаб интерфейса", self.scale)
        self.scale.setToolTip("Также можно менять масштаб Ctrl+ плюс/минус, Ctrl+0 — авто.")
        self.auto = CheckBox("Проверять обновления при запуске")
        self.auto.setChecked(settings["check_updates"])
        form.addRow(self.auto)
        note = QLabel("Ключ нужен только для чата. Медиа не отправляются.")
        note.setWordWrap(True)
        form.addRow(note)
        form.addRow(button("Удалить ключ этого API", self.forget),
                    button("Сохранить", self.save, True))

    def showEvent(self, event):
        super().showEvent(event)
        dark_title_bar(self)

    def set_models(self, names, selected):
        self.model.clear()
        values = list(dict.fromkeys([*names, selected])) if selected else list(dict.fromkeys(names))
        for name in values:
            self.model.addItem(models.label(name), name)
            self.model.setItemData(self.model.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
        if selected:
            self.model.setCurrentIndex(self.model.findData(selected))

    def custom_model(self):
        name, okay = QInputDialog.getText(self, "Другая модель", "Идентификатор от вашего провайдера:")
        if okay and name.strip():
            name = name.strip()
            if self.model.findData(name) < 0:
                self.model.addItem(models.label(name), name)
            self.model.setCurrentIndex(self.model.findData(name))

    def fetch_models(self):
        if self.catalog_reply:
            return
        try:
            base = core.endpoint(self.inputs["endpoint"].text())
            key = core.gateway.validate_key(self.key.text().strip()) if self.key.text().strip() else core.load_key(base)
            request = QNetworkRequest(QUrl(base + "/v1/models"))
            request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                                 QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
            request.setTransferTimeout(20_000)
            request.setRawHeader(b"Authorization", ("Bearer " + key).encode())
            request.setRawHeader(b"anthropic-version", b"2023-06-01")
            reply = self.catalog.get(request)
            self.catalog_reply = reply
            self.model_refresh.setEnabled(False)
            self.model_status.setText("Получаем список моделей у выбранного провайдера…")
            reply.finished.connect(lambda: self.catalog_finished(reply, base))
        except Exception as exc:
            self.model_status.setText(str(exc))

    def catalog_finished(self, reply, base):
        if reply is not self.catalog_reply:
            return
        self.catalog_reply = None
        self.model_refresh.setEnabled(True)
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = reply.error()
        data = bytes(reply.readAll())
        reply.deleteLater()
        try:
            if core.endpoint(self.inputs["endpoint"].text()) != base:
                self.model_status.setText("Адрес API изменён. Обновите список ещё раз.")
                return
            if code == 401 or code == 403:
                raise ValueError("Ключ не принят. Проверьте его в настройках.")
            if code != 200 or error != QNetworkReply.NetworkError.NoError:
                raise ValueError("Не удалось получить список. Можно выбрать предустановленный вариант.")
            if len(data) > 4_000_000:
                raise ValueError("Ответ со списком моделей слишком большой.")
            available = models.catalog_ids(json.loads(data))
            if not available:
                raise ValueError("Провайдер не вернул модели Claude. Проверьте совместимость API.")
            selected = self.model.currentData()
            self.set_models(available, selected)
            self.model_status.setText(f"Получено моделей: {len(available)}." +
                                      (" Сохранённая модель отсутствует в списке — выберите доступную."
                                       if selected not in available else ""))
        except (ValueError, TypeError) as exc:
            self.model_status.setText(str(exc))

    def choose(self, edit):
        path = QFileDialog.getExistingDirectory(self, "Выберите папку", edit.text())
        if path:
            edit.setText(path)

    def forget(self):
        try:
            path = core.credential_path(self.inputs["endpoint"].text())
            if QMessageBox.question(self, "Удаление ключа", "Удалить локальную копию ключа?") == QMessageBox.StandardButton.Yes:
                path.unlink(missing_ok=True)
                self.key.clear()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    def save(self):
        try:
            self.value.update({key: edit.text().strip() for key, edit in self.inputs.items()})
            self.value["model"] = self.model.currentData()
            self.value["check_updates"] = self.auto.isChecked()
            self.value["ui_scale"] = self.scale.currentData()
            if not self.value["projects"]:
                raise ValueError("Выберите папку проектов.")
            self.value["endpoint"] = core.endpoint(self.value["endpoint"])
            if self.key.text():
                if QMessageBox.question(self, "Ключ API", "Сохранить ключ для " + self.value["endpoint"] + "?") != QMessageBox.StandardButton.Yes:
                    return
                core.save_key(self.value["endpoint"], self.key.text())
            core.save_settings(self.value)
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка сохранения", str(exc))


class ConfigForm(QWidget):
    def __init__(self):
        super().__init__()
        self.base = {}
        self.fields = {}
        form = QFormLayout(self)
        self.form = form
        for key, label in (
            ("duration", "Хронометраж, с"), ("outro", "Финал, с"),
            ("width", "Ширина, px"), ("height", "Высота, px"), ("fps", "FPS"),
            ("cut1", "Переход 1, с"), ("cut2", "Переход 2, с"), ("transition", "Длительность перехода, с"),
            ("candle_width", "Ширина свечи, %"), ("candle_x", "Центр свечи X, %"),
            ("candle_y", "Низ свечи Y, %"), ("peak", "Пик зума, % времени"),
            ("zoom", "Масштаб зума, %"), ("glow", "Рефлекс, %"),
            ("nature_volume", "Природа, %"), ("fire_volume", "Огонь, %"),
            ("heartbeat_volume", "Пульс, %"), ("candle_composite", "Композитинг свечи"), ("blend", "Наложение в прежнем режиме"),
            ("encoder", "Кодировщик"), ("heartbeat_auto", "Синтезировать пульс"), ("dna_pulse", "Пульсация спирали по басу"),
        ):
            if key in ("blend", "encoder", "candle_composite"):
                widget = QComboBox()
                choices = {
                    "blend": (("Экран", "screen"), ("Осветление", "lighten")),
                    "candle_composite": (("Автоматические маски", "auto"), ("Маски из старого проекта", "layers"), ("Прежний режим", "legacy")),
                    "encoder": (("Автоматически", "auto"), ("Процессор (CPU)", "libx264"), ("Видеокарта NVIDIA", "h264_nvenc")),
                }[key]
                for title, value in choices:
                    widget.addItem(title, value)
            elif key in ("heartbeat_auto", "dna_pulse"):
                widget = CheckBox()
            elif key in ("width", "height", "fps"):
                widget = QSpinBox()
                widget.setRange(1, 8192 if key != "fps" else 120)
            else:
                widget = QDoubleSpinBox()
                widget.setDecimals(2)
                widget.setRange(0, 86400 if key in ("duration", "outro", "cut1", "cut2", "transition") else 112 if key == "zoom" else 100)
                widget.setSingleStep(1)
            self.fields[key] = widget
            form.addRow(label, widget)
        self.percent = {"candle_width", "candle_x", "candle_y", "peak", "zoom", "glow",
                        "nature_volume", "fire_volume", "heartbeat_volume"}

    def load(self, value):
        self.base = dict(value)
        self.setEnabled(bool(value))
        if not value:
            return
        short = value["profile"] == "short"
        self.fields["duration"].setSpecialValueText("По длине трека" if short else "")
        values = dict(value, cut1=value["phase_cuts"][0], cut2=value["phase_cuts"][1])
        for key, widget in self.fields.items():
            self.form.setRowVisible(widget, (key in {"duration", "width", "height", "fps", "encoder", "dna_pulse"})
                                    if short else key != "dna_pulse")
            item = values[key]
            if isinstance(widget, QComboBox):
                widget.setCurrentIndex(widget.findData(item))
            elif isinstance(widget, QCheckBox):
                widget.setChecked(item)
            else:
                widget.setValue(item * 100 if key in self.percent else item)

    def value(self):
        result = self.base.copy()
        for key, widget in self.fields.items():
            if isinstance(widget, QComboBox):
                item = widget.currentData()
            elif isinstance(widget, QCheckBox):
                item = widget.isChecked()
            else:
                item = widget.value() / 100 if key in self.percent else widget.value()
                original = self.base["phase_cuts"][0 if key == "cut1" else 1] if key in ("cut1", "cut2") else self.base[key]
                scale = 100 if key in self.percent else 1
                if isinstance(widget, QDoubleSpinBox) and round(original * scale, widget.decimals()) == widget.value():
                    item = original
                elif item == original:
                    item = original
            result[key] = item
        result["phase_cuts"] = [result.pop("cut1"), result.pop("cut2")]
        return result


def app_icon():
    return QIcon(str(core.runtime_path() / "assets" / "magic_svet_lab.ico"))


class WildberriesDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        from wb_cards import PREVIEWS

        self.studio = studio
        self.setWindowTitle("Карточки Wildberries")
        self.preview_names = PREVIEWS
        self.project = None
        self.stamp = None
        self.delivery_ready = False
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.choose_button = button("Открыть card.json…", self.choose)
        self.template_button = button("Создать шаблон…", self.create_template)
        toolbar.addWidget(self.choose_button)
        toolbar.addWidget(self.template_button)
        toolbar.addWidget(button("Инструкция", self.open_instructions))
        layout.addLayout(toolbar)
        self.status = QLabel("Откройте файл карточки или создайте шаблон для своих материалов.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.tabs = QTabWidget()
        self.images = []
        for title in ("Фото", "Начало", "Середина", "Конец"):
            frame = QLabel("Нет предпросмотра")
            frame.setAlignment(Qt.AlignmentFlag.AlignCenter)
            frame.setMinimumSize(250, 330)
            self.tabs.addTab(frame, title)
            self.images.append(frame)
        layout.addWidget(self.tabs)
        actions = QHBoxLayout()
        self.preview_button = button("Предпросмотр", self.start_preview)
        self.render_button = button("Утвердить и собрать", self.start_render, True)
        self.stop_button = button("Остановить", studio.cancel_worker)
        actions.addWidget(self.preview_button)
        actions.addWidget(self.render_button)
        actions.addWidget(self.stop_button)
        layout.addLayout(actions)
        links = QHBoxLayout()
        self.full_button = button("Открыть кадр", self.open_frame)
        self.delivery_button = button("Папка результата", lambda: studio.open_folder(self.project / "output" / "delivery"))
        self.close_button = button("Закрыть", self.reject)
        links.addWidget(self.full_button)
        links.addWidget(self.delivery_button)
        links.addStretch()
        links.addWidget(self.close_button)
        layout.addLayout(links)
        self.set_busy(False)

    def set_busy(self, busy):
        self.choose_button.setEnabled(not busy)
        self.template_button.setEnabled(not busy)
        self.preview_button.setEnabled(not busy and self.project is not None)
        self.render_button.setEnabled(not busy and self.stamp is not None and not self.delivery_ready)
        self.stop_button.setEnabled(busy)
        self.full_button.setEnabled(not busy and self.stamp is not None)
        self.delivery_button.setEnabled(not busy and self.delivery_ready)
        self.close_button.setEnabled(not busy)

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Открыть карточку Wildberries",
                                             self.studio.settings["projects"], "Карточка (card.json)")
        if name:
            path = Path(name)
            if path.name.casefold() != "card.json":
                self.studio.warning("Выберите файл card.json.")
                return
            self.set_project(path.parent)

    def set_project(self, project):
        self.project = project
        self.stamp = None
        self.delivery_ready = (project / "output" / "delivery").is_dir()
        for frame in self.images:
            frame.setText("Нет предпросмотра")
        self.status.setText(str(project))
        self.set_busy(False)

    def create_template(self):
        folder = QFileDialog.getExistingDirectory(self, "Папка карточки Wildberries", self.studio.settings["projects"])
        if not folder:
            return
        path = Path(folder) / "card.json"
        config = {"title": "Название артефакта", "formula": "Руническая формула", "candle": "candle.jpg",
                  "background": "background.jpg", "logo": "logo_herb.png",
                  "spiral": "dna_spiral.png", "spiral_video": "dna_spiral.mp4"}
        try:
            with path.open("x", encoding="utf-8") as stream:
                json.dump(config, stream, ensure_ascii=False, indent=2)
        except FileExistsError:
            self.studio.warning("В этой папке уже есть card.json. Откройте его кнопкой «Открыть card.json».")
            return
        except OSError as exc:
            self.studio.warning(str(exc))
            return
        self.set_project(path.parent)
        self.status.setText("Шаблон создан. Заполните его в текстовом редакторе и добавьте исходники в папку.")
        self.studio.open_folder(path.parent)

    def open_instructions(self):
        path = core.runtime_path() / "docs" / "WB_CARDS.md"
        if not path.is_file():
            path = core.runtime_path() / "WB_CARDS.md"
        dialog = QDialog(self)
        dialog.setWindowTitle("Инструкция по карточкам Wildberries")
        layout = QVBoxLayout(dialog)
        content = QTextBrowser()
        content.setOpenExternalLinks(True)
        try:
            content.setMarkdown(path.read_text(encoding="utf-8"))
        except OSError as exc:
            self.studio.warning(str(exc))
            return
        layout.addWidget(content)
        layout.addWidget(button("Закрыть", dialog.accept))
        dialog.resize(720, 600)
        dialog.exec()

    def open_frame(self):
        self.studio.open_folder(self.project / "output" / self.preview_names[self.tabs.currentIndex()])

    def start_preview(self):
        self.set_project(self.project)
        self.studio.start_request("wb-preview", {"project": str(self.project)})
        self.set_busy(True)

    def start_render(self):
        if QMessageBox.question(self, "Утвердить карточку Wildberries?",
                                "Вы проверили фото и три кадра? Собрать JPG и MP4?") != QMessageBox.StandardButton.Yes:
            return
        self.studio.start_request("wb-render", {"project": str(self.project), "stamp": self.stamp})
        self.set_busy(True)

    def complete(self, action, data):
        if action == "wb-preview":
            self.stamp = data.get("stamp")
            for frame, name in zip(self.images, self.preview_names):
                pixmap = QPixmap(str(self.project / "output" / name))
                frame.setPixmap(pixmap.scaled(260, 345, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
            self.tabs.setCurrentIndex(0)
            self.status.setText("Фото и три кадра готовы. Просмотрите их перед сборкой.")
        else:
            self.delivery_ready = True
            self.status.setText("Фотокарточка и видеообложка готовы.")
        self.set_busy(False)

    def reject(self):
        if not self.studio.worker:
            super().reject()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Magic Svet® Lab")
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.settings = core.settings()
        self.project = None
        self.history = []
        self.session = None
        self.rows = []
        self.proposal = None
        self.worker = None
        self.worker_action = ""
        self.worker_data = {}
        self.worker_request = None
        self.cancelled = False
        self.update_info = None
        self.check_process = None
        self.pending_update = None
        self.wb_dialog = None
        self.chat = ChatClient(self)
        self.chat.text.connect(self.on_chat_text)
        self.chat.proposal.connect(self.on_proposal)
        self.chat.done.connect(self.on_chat_done)
        self.build()
        self.apply_interface_scale(self.settings["ui_scale"], initial=True)
        self.restore_window_state()
        self.zoom_shortcuts = []
        for sequence, action in (("Ctrl+=", lambda: self.change_scale(1)), ("Ctrl++", lambda: self.change_scale(1)),
                                 ("Ctrl+-", lambda: self.change_scale(-1)), ("Ctrl+0", lambda: self.set_scale(0))):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(action)
            self.zoom_shortcuts.append(shortcut)
        self.refresh_projects()
        if self.settings["check_updates"]:
            QTimer.singleShot(1200, lambda: self.check_updates(False))

    def build(self):
        main = QWidget()
        outer = QVBoxLayout(main)
        self.outer_layout = outer
        outer.setContentsMargins(18, 15, 18, 14)
        top = QHBoxLayout()
        brand = QLabel("Magic Svet® Lab")
        brand.setObjectName("brand")
        top.addWidget(brand)
        top.addStretch()
        top.addWidget(button("Карточки WB", self.show_wb))
        top.addWidget(button("Настройки", self.show_settings))
        top.addWidget(button("О программе", self.about))
        outer.addLayout(top)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.split = split
        split.setChildrenCollapsible(False)
        outer.addWidget(split, 1)
        sidebar = QWidget()
        self.sidebar = sidebar
        left = QVBoxLayout(sidebar)
        left.addWidget(section("ПРОЕКТЫ"))
        left.addWidget(button("+  Новый проект", lambda: self.new_project(False), True))
        left.addWidget(button("+  1 фон + 1 трек", lambda: self.new_project(False, short=True)))
        left.addWidget(button("Тестовый выпуск · 18 с", lambda: self.new_project(True)))
        left.addWidget(button("Открыть существующий…", self.open_project))
        self.project_list = QListWidget()
        self.project_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.project_list.currentRowChanged.connect(self.select_project)
        left.addWidget(self.project_list, 3)
        left.addWidget(section("СЕССИИ ЧАТА"))
        left.addWidget(button("+  Новая сессия", self.new_session))
        self.session_list = QListWidget()
        self.session_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.session_list.currentRowChanged.connect(self.select_session)
        left.addWidget(self.session_list, 2)
        left.addWidget(button("Папка проекта", lambda: self.open_folder(self.project)))
        split.addWidget(sidebar)

        center = QWidget()
        self.center = center
        central = QVBoxLayout(center)
        self.chat_title = section("ЧАТ · выберите проект")
        central.addWidget(self.chat_title)
        workflow = QFrame()
        workflow.setObjectName("workflow")
        guide = QVBoxLayout(workflow)
        self.guide_layout = guide
        guide.setContentsMargins(14, 11, 14, 11)
        self.workflow_title = QLabel()
        self.workflow_title.setObjectName("workflowTitle")
        self.workflow_text = QLabel()
        self.workflow_text.setWordWrap(True)
        guide.addWidget(self.workflow_title)
        guide.addWidget(self.workflow_text)
        guide_actions = QHBoxLayout()
        self.workflow_button = button("Начать", self.workflow_next, True)
        self.example_button = button("Пример сообщения", self.fill_example)
        guide_actions.addWidget(self.workflow_button)
        guide_actions.addWidget(self.example_button)
        guide_actions.addStretch()
        guide.addLayout(guide_actions)
        central.addWidget(workflow)
        self.transcript = SafeBrowser()
        self.transcript.setAcceptDrops(False)
        self.transcript.setOpenLinks(False)
        self.transcript.setOpenExternalLinks(False)
        central.addWidget(self.transcript, 1)
        self.share = CheckBox("Передать в чат сводку анализа для этого сообщения")
        self.share.setToolTip("Без названий файлов и путей. Аудио, видео и изображения не отправляются.")
        central.addWidget(self.share)
        self.composer = QPlainTextEdit()
        self.composer.setAcceptDrops(False)
        self.composer.setPlaceholderText("Напишите вопрос или нажмите «Пример сообщения»…")
        self.composer.setMaximumHeight(125)
        central.addWidget(self.composer)
        controls = QHBoxLayout()
        controls.addWidget(button("+ Файлы", self.attach_files))
        controls.addWidget(button("+ Папка", self.attach_folder))
        controls.addStretch()
        self.stop_chat = button("Отменить", lambda: self.chat.cancel())
        self.send_button = button("Отправить  →", self.send_chat, True)
        controls.addWidget(self.stop_chat)
        controls.addWidget(self.send_button)
        central.addLayout(controls)
        split.addWidget(center)

        right = QWidget()
        self.studio = right
        studio = QVBoxLayout(right)
        studio.addWidget(section("МОНТАЖ"))
        self.tabs = QTabWidget()
        studio.addWidget(self.tabs, 1)
        source = QWidget()
        source_layout = QVBoxLayout(source)
        self.source_note = QLabel("Перетащите исходники или выберите файлы/папку.")
        self.source_note.setWordWrap(True)
        source_layout.addWidget(self.source_note)
        self.table = QTableWidget(0, 3)
        self.table.setAcceptDrops(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(["Файл", "Анализ", "Роль"])
        self.table.verticalHeader().hide()
        self.table.setCornerButtonEnabled(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        source_layout.addWidget(self.table, 1)
        self.import_button = button("Импортировать", self.import_sources, True)
        self.analysis_button = button("Анализ проекта", self.analyze)
        self.analysis_summary_button = button("Сводка анализа", self.show_analysis)
        source_layout.addWidget(self.import_button)
        source_layout.addWidget(self.analysis_button)
        source_layout.addWidget(self.analysis_summary_button)
        self.source_status = QLabel()
        self.source_status.setWordWrap(True)
        source_layout.addWidget(self.source_status)
        self.tabs.addTab(source, "Исходники")

        edit = QWidget()
        edit_layout = QVBoxLayout(edit)
        self.configuration = ConfigForm()
        config_scroll = QScrollArea()
        config_scroll.setWidgetResizable(True)
        config_scroll.setWidget(self.configuration)
        edit_layout.addWidget(QLabel("Параметры выпуска · изменения требуют новых кадров"))
        edit_layout.addWidget(config_scroll, 1)
        edit_layout.addWidget(button("Сохранить параметры", self.save_config, True))
        self.proposal_label = QLabel("Нет предложений модели.")
        self.proposal_label.setWordWrap(True)
        edit_layout.addWidget(self.proposal_label)
        edit_layout.addWidget(button("Рассмотреть предложение ИИ", self.apply_proposal))
        self.tabs.addTab(edit, "Монтаж")

        preview = QWidget()
        preview_layout = QVBoxLayout(preview)
        self.preview_button = button("Создать три кадра", self.preview, True)
        preview_layout.addWidget(self.preview_button)
        self.preview_status = QLabel("Кадры приблизительные. Проверьте посадку свечи и пламя.")
        self.preview_status.setWordWrap(True)
        preview_layout.addWidget(self.preview_status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        frames = QWidget()
        frame_layout = QVBoxLayout(frames)
        self.images = []
        for name, key in zip(("Начало", "Пик", "Финал"), ("start", "peak", "end")):
            frame_layout.addWidget(section(name))
            label = FramePreview()
            label.setMinimumHeight(190)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setToolTip("Двойной щелчок — увеличить")
            label.mouseDoubleClickEvent = lambda event, frame=key: self.view_frame(frame)
            self.images.append(label)
            frame_layout.addWidget(label)
        scroll.setWidget(frames)
        preview_layout.addWidget(scroll, 1)
        self.render_button = button("Утвердить и рендерить", self.render, True)
        self.results_button = button("Открыть результаты", self.open_results)
        self.export_button = button("Копировать результаты", self.export)
        preview_layout.addWidget(self.render_button)
        preview_layout.addWidget(self.results_button)
        preview_layout.addWidget(self.export_button)
        self.tabs.addTab(preview, "Кадры")

        self.task_status = QLabel("Готово")
        self.task_status.setWordWrap(True)
        studio.addWidget(self.task_status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        studio.addWidget(self.progress)
        self.cancel_operation = button("Остановить операцию", self.cancel_worker)
        studio.addWidget(self.cancel_operation)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 3)
        split.setStretchFactor(2, 2)
        self.setCentralWidget(main)
        self.refresh_controls()

    def apply_interface_scale(self, requested, initial=False):
        screen = self.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry()
        percent = core.effective_ui_scale(requested, area.width(), area.height())
        self.interface_scale = percent
        px = lambda value: scaled_pixels(value, percent)
        application = QApplication.instance()
        application.setStyleSheet(scaled_style(percent))
        font = QFont("Segoe UI")
        font.setPixelSize(px(15))
        self.transcript.document().setDefaultFont(font)
        self.outer_layout.setContentsMargins(px(16), px(12), px(16), px(12))
        self.guide_layout.setContentsMargins(px(12), px(9), px(12), px(9))
        self.split.setHandleWidth(px(5))
        self.sidebar.setMinimumWidth(min(px(205), int(area.width() * .23)))
        self.center.setMinimumWidth(min(px(300), int(area.width() * .32)))
        self.studio.setMinimumWidth(min(px(325), int(area.width() * .36)))
        self.setMinimumSize(min(px(900), int(area.width() * .96)), min(px(570), int(area.height() * .95)))
        self.composer.setMaximumHeight(px(125))
        self.table.verticalHeader().setDefaultSectionSize(px(31))
        for label in self.images:
            label.setMinimumHeight(px(190))
            label.fit_image()
        if initial:
            self.resize(int(area.width() * .94), int(area.height() * .92))
            self.move(area.center() - self.rect().center())
            self.split.setSizes([int(area.width() * .18), int(area.width() * .50), int(area.width() * .32)])

    def set_scale(self, percent):
        if self.settings["ui_scale"] == percent:
            return
        try:
            settings = self.settings | {"ui_scale": core.ui_scale(percent)}
            core.save_settings(settings)
            self.settings = settings
            self.apply_interface_scale(settings["ui_scale"])
        except (OSError, ValueError) as exc:
            self.warning(exc)

    def change_scale(self, direction):
        choices = [value for value in core.UI_SCALES if value]
        current = self.interface_scale
        candidates = [value for value in choices if value > current] if direction > 0 else [
            value for value in choices if value < current]
        if candidates:
            self.set_scale(min(candidates) if direction > 0 else max(candidates))

    def restore_window_state(self):
        try:
            state = core.read_json(core.data_dir() / "window.json", {})
            encoded = state.get("geometry", "")
            if encoded and self.restoreGeometry(QByteArray.fromBase64(encoded.encode("ascii"))):
                sizes = state.get("split")
                if isinstance(sizes, list) and len(sizes) == 3 and all(type(value) is int and value > 0 for value in sizes):
                    self.split.setSizes(sizes)
                return
        except (ValueError, OSError, TypeError, AttributeError):
            pass
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def save_window_state(self):
        try:
            core.atomic_json(core.data_dir() / "window.json", {
                "geometry": bytes(self.saveGeometry().toBase64()).decode("ascii"),
                "split": self.split.sizes(),
            })
        except (ValueError, OSError):
            pass

    def showEvent(self, event):
        super().showEvent(event)
        dark_title_bar(self)
        if not getattr(self, "_screen_connected", False) and self.windowHandle():
            self.windowHandle().screenChanged.connect(lambda _: self.apply_interface_scale(self.settings["ui_scale"]))
            self._screen_connected = True

    def refresh_controls(self):
        busy = bool(self.worker or self.chat.busy)
        self.project_list.setEnabled(not busy)
        self.session_list.setEnabled(not busy)
        self.send_button.setEnabled(bool(self.project and self.session and not busy))
        self.stop_chat.setEnabled(self.chat.busy)
        self.cancel_operation.setEnabled(self.worker is not None)
        self.refresh_workflow(busy)
        output = self.project / "output" if self.project else None
        stage = getattr(self, "stage", "welcome")
        self.import_button.setEnabled(bool(self.project and self.rows and not busy))
        self.analysis_button.setEnabled(bool(self.project and stage not in ("sources", "welcome") and not busy))
        self.analysis_summary_button.setEnabled(bool(output and (output / "analysis.json").is_file() and not busy))
        self.preview_button.setEnabled(bool(stage in ("preview", "render") and not busy))
        self.render_button.setEnabled(bool(stage == "render" and not busy))
        self.results_button.setEnabled(bool(output and output.is_dir() and not busy))
        self.export_button.setEnabled(bool(stage == "done" and not busy))
        if not busy and self.pending_update:
            QTimer.singleShot(0, self.offer_pending)

    def refresh_workflow(self, busy=False):
        if not busy:
            self.stage = core.project_stage(self.project)
        stage = getattr(self, "stage", "welcome")
        demo = core.is_demo_project(self.project)
        prefix = "Тестовый выпуск · " if demo else ""
        config = self.configuration.base
        source_hint = "Назначьте роли: свеча, три фона, три трека и герб."
        if config.get("profile") == "short":
            source_hint = "Добавьте одно фото или видео фона и один трек."
        elif config.get("candle_composite") in ("auto", "layers"):
            source_hint += " Приложение выделит свечу и пламя при предпросмотре."
        steps = {
            "welcome": ("Начните с проекта", "Создайте проект или запустите тест на 18 секунд.", "Создать тестовый выпуск"),
            "sources": ("1. Добавьте исходники", source_hint, "Импортировать" if self.rows else "Добавить файлы"),
            "analyze": (prefix + "1. Анализ" if demo else "2. Анализ", "Тест готов. Чат не нужен." if demo else "Проверьте видео и звук.", "Анализировать"),
            "preview": (prefix + "2. Контрольные кадры" if demo else "3. Контрольные кадры", "Проверьте три кадра справа." if demo else "Согласуйте план и создайте кадры.", "Создать три кадра"),
            "render": (prefix + "3. Рендер" if demo else "4. Рендер", "Проверьте начало, пик и финал.", "Утвердить и собрать видео"),
            "done": ("Видео готово", "", "Открыть видео"),
            "result": ("Найден результат", "Проверьте отчёт.", "Открыть результаты"),
        }
        title, description, action = steps[stage]
        self.workflow_title.setText(title)
        self.workflow_text.setText(description)
        self.workflow_text.setVisible(bool(description))
        self.workflow_button.setText(action)
        self.workflow_button.setEnabled(not busy)
        self.example_button.setEnabled(bool(self.project and not busy))

    def workflow_next(self):
        if not self.require_idle(False):
            return
        stage = core.project_stage(self.project)
        if stage == "welcome":
            self.new_project(True)
        elif stage == "sources":
            self.import_sources() if self.rows else self.attach_files()
        elif stage == "analyze":
            self.analyze()
        elif stage == "preview":
            self.preview()
        elif stage == "render":
            self.tabs.setCurrentIndex(2)
            self.render()
        elif stage == "done":
            self.open_folder(self.project / "output" / "final.mp4")
        elif stage == "result":
            self.open_results()

    def fill_example(self):
        if not self.require_idle():
            return
        if core.is_demo_project(self.project):
            text = "Объясни, как проверить этот 18-секундный тестовый выпуск и на что смотреть в трёх контрольных кадрах."
        elif core.project_stage(self.project) == "sources":
            text = "Какие исходники нужны для монтажа и как распределить их по ролям?"
        else:
            text = "Помоги согласовать план монтажа: положение свечи, тайминги трёх фаз и звуковые акценты. Какие данные ещё уточнить?"
        self.composer.setPlainText(text)
        self.composer.setFocus()

    def warning(self, message):
        QMessageBox.warning(self, "Magic Svet® Lab", str(message))

    def require_idle(self, project=True):
        if self.worker or self.chat.busy:
            self.warning("Сначала дождитесь окончания операции или отмените её.")
            return False
        if project and not self.project:
            self.warning("Выберите или создайте проект.")
            return False
        return True

    def refresh_projects(self, selected=None):
        self.projects = core.list_projects(self.settings["projects"])
        if selected and selected not in self.projects:
            self.projects.append(selected)
        self.project_list.blockSignals(True)
        self.project_list.clear()
        for path in self.projects:
            self.project_list.addItem(path.name)
        if selected in self.projects:
            self.project_list.setCurrentRow(self.projects.index(selected))
        self.project_list.blockSignals(False)
        if selected in self.projects:
            self.select_project(self.projects.index(selected))
        elif self.projects:
            self.project_list.setCurrentRow(0)
        else:
            self.project = self.session = None
            self.history = []
            self.rows = []
            self.render_sources()
            self.refresh_sessions()
            self.refresh_project()

    def select_project(self, index):
        if index < 0 or self.worker or self.chat.busy:
            return
        self.project = self.projects[index]
        self.rows = []
        self.proposal = None
        self.render_sources()
        try:
            self.history = core.sessions(self.project)
            if not isinstance(self.history, list):
                raise ValueError("Неверный формат истории.")
            self.session = self.history[-1] if self.history else None
            if not self.session:
                self.new_session()
            self.refresh_sessions()
            self.refresh_project()
        except (ValueError, OSError) as exc:
            self.warning(exc)
            self.session = None
            self.refresh_controls()

    def refresh_project(self):
        self.chat_title.setText("ЧАТ  ·  " + (self.project.name if self.project else "выберите проект"))
        self.proposal_label.setText("Нет предложений модели.")
        self.configuration.load(core.config(self.project) if self.project else {})
        self.show_frames()
        self.update_source_status()
        self.show_chat()
        self.refresh_controls()

    def open_project(self):
        if not self.require_idle(False):
            return
        path = QFileDialog.getExistingDirectory(self, "Выберите папку существующего проекта", self.settings["projects"])
        if path:
            if not core.is_project(path):
                self.warning("Нет project.json или папки input.")
                return
            self.refresh_projects(Path(path).resolve())

    def new_project(self, demo, short=False):
        if not self.require_idle(False):
            return
        default = ""
        if demo:
            index = 1
            while (Path(self.settings["projects"]) / f"test-{index:02d}").exists():
                index += 1
            default = f"test-{index:02d}"
        title = "Короткий проект · 1 фон + 1 трек" if short else "Тестовый выпуск" if demo else "Новый проект"
        name, okay = QInputDialog.getText(self, title,
                                          "Название теста:" if demo else "Название проекта:", text=default)
        if okay:
            try:
                path = core.project_path(self.settings["projects"], name)
                if path.exists():
                    raise FileExistsError("Проект уже существует; данные не перезаписаны.")
                self.new_path = path
                self.start_worker("demo" if demo else "init-short" if short else "init", path)
            except Exception as exc:
                self.warning(exc)

    def new_session(self):
        if not self.require_idle():
            return
        self.session = {"id": uuid.uuid4().hex, "title": datetime.now().strftime("Сессия %d.%m %H:%M"), "messages": []}
        self.history.append(self.session)
        self.persist()
        self.refresh_sessions()
        self.show_chat()

    def refresh_sessions(self):
        self.session_list.blockSignals(True)
        self.session_list.clear()
        for item in self.history:
            self.session_list.addItem(item["title"])
        if self.session in self.history:
            self.session_list.setCurrentRow(self.history.index(self.session))
        self.session_list.blockSignals(False)
        self.refresh_controls()

    def select_session(self, index):
        if index >= 0 and not self.worker and not self.chat.busy:
            self.session = self.history[index]
            self.show_chat()

    def persist(self):
        if self.project:
            core.save_sessions(self.project, self.history)

    def show_chat(self):
        messages = self.session["messages"] if self.session else []
        text = "\n\n---\n\n".join(("### Вы" if item["role"] == "user" else "### Magic Svet® Lab") +
                           "\n\n" + item["text"] + ("\n\n_" + item["error"] + "_" if item.get("error") else "")
                           for item in messages)
        if not text:
            text = "Напишите вопрос о монтаже или выберите «Пример сообщения»."
        self.transcript.document().setMarkdown(
            text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        bar = self.transcript.verticalScrollBar()
        bar.setValue(bar.maximum())

    def send_chat(self):
        if not self.require_idle():
            return
        text = self.composer.toPlainText().strip()
        if not text:
            return
        messages = self.session["messages"]
        messages.append({"role": "user", "text": text})
        messages.append({"role": "assistant", "text": ""})
        try:
            self.chat.start(self.settings, messages, self.project, self.share.isChecked())
        except Exception as exc:
            messages.pop()
            messages.pop()
            self.warning(exc)
            return
        if len(messages) == 2:
            self.session["title"] = text[:45].replace("\n", " ")
            self.refresh_sessions()
        self.composer.clear()
        self.share.setChecked(False)
        self.persist()
        self.show_chat()
        self.refresh_controls()

    def on_chat_text(self, text):
        self.session["messages"][-1]["text"] += text
        self.show_chat()

    def on_chat_done(self, reason):
        if reason:
            self.session["messages"][-1]["error"] = reason
        self.persist()
        self.show_chat()
        self.refresh_controls()

    def on_proposal(self, changes):
        self.proposal = changes
        self.proposal_label.setText("ИИ предложил: " + ", ".join(changes))

    def apply_proposal(self):
        if not self.require_idle() or not self.proposal:
            return
        try:
            result = core.proposed_config(self.project, self.proposal)
            text = json.dumps(self.proposal, ensure_ascii=False, indent=2)
            if QMessageBox.question(self, "Применить изменения?", text) == QMessageBox.StandardButton.Yes:
                core.save_config(self.project, result)
                self.proposal = None
                self.refresh_project()
        except Exception as exc:
            self.warning(exc)

    def attach_files(self):
        if not self.require_idle():
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Выберите исходники", "", "Медиа (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.wav *.mp3 *.flac *.m4a *.aac *.ogg *.opus *.png)")
        self.attach(files)

    def attach_folder(self):
        if self.require_idle():
            path = QFileDialog.getExistingDirectory(self, "Выберите папку с исходниками")
            self.attach([path] if path else [])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self.project and not self.worker and not self.chat.busy:
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        self.attach(paths)
        event.acceptProposedAction()

    def attach(self, paths):
        if paths and self.require_idle():
            self.tabs.setCurrentIndex(0)
            self.start_request("inspect", {"paths": paths})

    def render_sources(self):
        active = core.config(self.project) if self.project else {"profile": "protocol", "candle_composite": "legacy"}
        profile = active["profile"]
        slots = core.SHORT_SLOTS if profile == "short" else core.SLOTS
        self.table.setRowCount(0)
        if not self.rows:
            paths = sorted(p for p in (self.project / "input").iterdir() if p.is_file()) if self.project else []
            self.table.setRowCount(len(paths))
            self.source_note.setText("Исходники этого проекта. Можно добавить другие файлы или папку."
                                     if paths else "Перетащите исходники или выберите файлы/папку.")
            report = {}
            if self.project:
                try:
                    report = core.read_json(self.project / "output" / "analysis.json", {})
                except (ValueError, OSError):
                    pass
            for index, path in enumerate(paths):
                slot = path.stem.lower()
                info = report.get(slot, {})
                details = "Ожидает анализа"
                if info and info.get("file") == path.name:
                    stream = info.get("stream", {})
                    duration = info.get("duration")
                    details = f"{duration:.1f} с" if isinstance(duration, (int, float)) else "Проверено"
                    if stream.get("width") and stream.get("height"):
                        details += f" · {stream['width']}×{stream['height']}"
                self.table.setItem(index, 0, QTableWidgetItem(path.name))
                self.table.setItem(index, 1, QTableWidgetItem(details))
                self.table.setItem(index, 2, QTableWidgetItem(slots.get(slot, "Не назначен")))
            return
        self.source_note.setText("Проверьте назначения новых файлов перед копированием в проект.")
        self.table.setRowCount(len(self.rows))
        suggested = core.suggest_slots(self.rows, profile)
        for index, row in enumerate(self.rows):
            path = Path(row["path"])
            info = row.get("info", {})
            self.table.setItem(index, 0, QTableWidgetItem(path.name))
            self.table.item(index, 0).setToolTip(str(path))
            stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
            details = row.get("error") or " · ".join(filter(None, [
                str(info.get("format", {}).get("duration", "")) + " с",
                f"{stream['width']}×{stream['height']}" if "width" in stream else "аудио",
                stream.get("avg_frame_rate", ""),
            ]))
            self.table.setItem(index, 1, QTableWidgetItem(details))
            combo = QComboBox()
            combo.addItem("Не импортировать", "")
            for slot, title in slots.items():
                if active["candle_composite"] == "auto" and slot.startswith("candle_"):
                    continue
                if core.compatible(path, info, slot, profile):
                    combo.addItem(title, slot)
            combo.setCurrentIndex(max(0, combo.findData(suggested[index])))
            self.table.setCellWidget(index, 2, combo)

    def import_sources(self):
        if not self.require_idle():
            return
        assignments = [(row["path"], row.get("info", {}), self.table.cellWidget(index, 2).currentData())
                       for index, row in enumerate(self.rows)]
        assignments = [item for item in assignments if item[2]]
        if not assignments:
            return
        if QMessageBox.question(self, "Подтвердить импорт",
                                "Скопировать выбранные файлы в проект? Оригиналы и существующие исходники не изменяются.") == QMessageBox.StandardButton.Yes:
            self.start_request("import", {"project": str(self.project), "assignments": assignments})

    def update_source_status(self):
        if not self.project:
            self.source_status.setText("Выберите проект.")
            return
        paths = [path for path in (self.project / "input").iterdir() if path.is_file()]
        self.source_status.setText(f"В проекте файлов: {len(paths)}" if paths else "В проекте пока нет исходников.")

    def save_config(self):
        if not self.require_idle():
            return
        try:
            value = self.configuration.value()
            core.save_config(self.project, value)
            self.show_frames()
            self.refresh_controls()
            self.task_status.setText("Параметры сохранены. Создайте новые кадры.")
        except Exception as exc:
            self.warning(exc)

    def analyze(self):
        if self.require_idle():
            self.start_worker("analyze", self.project)

    def show_analysis(self):
        if not self.project:
            return
        report = core.read_json(self.project / "output" / "analysis.json", {})
        if not report:
            self.warning("Сначала выполните анализ проекта.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Локальный анализ исходников")
        dialog.resize(670, 550)
        layout = QVBoxLayout(dialog)
        browser = QPlainTextEdit()
        browser.setReadOnly(True)
        sections = []
        for slot, info in report.items():
            stream = info.get("stream", {})
            details = [core.SLOTS.get(slot, slot) + " · " + info["file"],
                       "Длительность: " + str(info.get("duration")) + " с",
                       "Кодек: " + str(stream.get("codec_name", "—"))]
            if "width" in stream:
                details.append(f"Разрешение: {stream['width']}×{stream['height']} · FPS {stream.get('avg_frame_rate', '—')}")
            if "loudness_summary" in info:
                details.append("Громкость (EBU R128):\n" + info["loudness_summary"])
            sections.append("\n".join(details))
        browser.setPlainText("\n\n".join(sections))
        layout.addWidget(browser)
        layout.addWidget(button("Закрыть", dialog.accept))
        dialog.exec()

    def preview(self):
        if not self.require_idle():
            return
        if not (self.project / "output" / "analysis.json").is_file():
            self.warning("Сначала выполните анализ проекта.")
            return
        description = ("В тестовом выпуске используются готовые параметры. Создать три кадра?" if core.is_demo_project(self.project)
                       else "План, тайминги и положение свечи согласованы? Создать три контрольных кадра?")
        if self.configuration.base.get("profile") == "short":
            description = "Создать три контрольных кадра с выбранным фоном?"
        if QMessageBox.question(self, "Создание контрольных кадров", description) == QMessageBox.StandardButton.Yes:
            self.start_worker("preview", self.project)

    def show_frames(self):
        current = bool(self.project and core.preview_current(self.project))
        ready = "Кадры актуальны. Проверьте фон." if self.configuration.base.get("profile") == "short" else "Кадры актуальны. Проверьте посадку свечи и пламя."
        self.preview_status.setText(ready
                                    if current else "Нет актуальных кадров. После изменения параметров или исходников создайте новые.")
        for label, name in zip(self.images, ("start", "peak", "end")):
            path = self.project / "output" / f"preview_{name}.jpg" if self.project else None
            if path and path.is_file():
                label.set_source(QPixmap(str(path)))
            else:
                label.set_source(QPixmap())

    def view_frame(self, name):
        if not self.project:
            return
        path = self.project / "output" / f"preview_{name}.jpg"
        if not path.is_file():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Контрольный кадр")
        layout = QVBoxLayout(dialog)
        label = QLabel()
        pixmap = QPixmap(str(path))
        screen = self.screen().availableGeometry()
        label.setPixmap(pixmap.scaled(int(screen.width() * 0.8), int(screen.height() * 0.7),
                                     Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(label)
        layout.addWidget(button("Закрыть", dialog.accept))
        dialog.exec()

    def render(self):
        if not self.require_idle():
            return
        if not core.preview_current(self.project):
            self.warning("Создайте и проверьте три кадра перед рендером.")
            return
        if QMessageBox.question(self, "Финальное подтверждение",
                                "Вы утвердили все три кадра именно для этой версии проекта? "
                                "Запустить полный рендер?") == QMessageBox.StandardButton.Yes:
            self.start_worker("render", self.project)

    def export(self):
        if not self.require_idle():
            return
        root = QFileDialog.getExistingDirectory(self, "Куда скопировать проверенные результаты?",
                                                 self.settings["results"] or str(self.project))
        if root:
            self.start_request("export", {"project": str(self.project), "root": root})

    def open_folder(self, path):
        if path and Path(path).exists():
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_results(self):
        if self.project:
            self.open_folder(self.project / "output")

    def start_request(self, action, data):
        request = core.data_dir() / "tasks" / (uuid.uuid4().hex + ".json")
        core.atomic_json(request, data)
        self.worker_request = request
        self.start_worker(action, request)

    def start_worker(self, action, argument):
        self.worker_action = action
        self.worker_data = {}
        self.worker_buffer = b""
        self.cancelled = False
        process = QProcess(self)
        self.worker = process
        process.setProcessEnvironment(self.worker_environment())
        process.readyReadStandardOutput.connect(self.read_worker)
        process.finished.connect(self.finish_worker)
        process.errorOccurred.connect(self.worker_error)
        command = core.engine_command(action, argument)
        self.task_status.setText("Запуск операции…")
        self.progress.setRange(0, 0)
        process.start(command[0], command[1:])
        self.refresh_controls()

    def worker_environment(self):
        environment = QProcessEnvironment.systemEnvironment()
        bundled = core.bundled_ffmpeg_directory()
        if bundled:
            environment.insert("PATH", str(bundled) + os.pathsep + environment.value("PATH"))
        environment.insert("PYTHONUTF8", "1")
        return environment

    def read_worker(self):
        if not self.worker:
            return
        self.worker_buffer += bytes(self.worker.readAllStandardOutput())
        while b"\n" in self.worker_buffer:
            raw, self.worker_buffer = self.worker_buffer.split(b"\n", 1)
            try:
                value = json.loads(raw)
            except ValueError:
                continue
            self.worker_data.update(value)
            if "status" in value:
                self.task_status.setText(value["status"])
                if self.wb_dialog and self.worker_action.startswith("wb-"):
                    self.wb_dialog.status.setText(value["status"])
            if "progress" in value:
                progress = value["progress"]
                self.progress.setRange(0, 0 if progress < 0 else 100)
                if progress >= 0:
                    self.progress.setValue(progress)

    def worker_error(self, error):
        if self.worker and error == QProcess.ProcessError.FailedToStart:
            self.worker_data["error"] = self.worker.errorString()
            self.finish_worker(1, QProcess.ExitStatus.CrashExit)

    def finish_worker(self, code, status):
        if not self.worker:
            return
        self.read_worker()
        process, self.worker = self.worker, None
        process.deleteLater()
        if self.worker_request:
            self.worker_request.unlink(missing_ok=True)
            self.worker_request = None
        self.progress.setRange(0, 100)
        self.refresh_controls()
        action, data = self.worker_action, self.worker_data
        wb_dialog = self.wb_dialog if action.startswith("wb-") else None
        if wb_dialog:
            wb_dialog.set_busy(False)
        if self.cancelled:
            self.task_status.setText("Операция отменена. Исходники не изменены.")
            if wb_dialog:
                wb_dialog.status.setText(self.task_status.text())
            self.progress.setValue(0)
            return
        if code or status != QProcess.ExitStatus.NormalExit:
            self.progress.setValue(0)
            message = data.get("error", "Операция завершилась с ошибкой.")
            self.task_status.setText(str(message)[:250])
            if wb_dialog:
                wb_dialog.status.setText(self.task_status.text())
            self.warning(message)
            return
        self.progress.setValue(100)
        if action in ("init", "init-short", "demo"):
            self.refresh_projects(self.new_path)
        elif action == "inspect":
            prior = {row["path"]: row for row in self.rows}
            prior.update({row["path"]: row for row in data.get("rows", [])})
            self.rows = list(prior.values())
            self.render_sources()
        elif action == "import":
            self.rows = []
            self.render_sources()
            self.update_source_status()
        elif action == "analyze":
            self.task_status.setText("Анализ сохранён в output/analysis.json.")
            self.render_sources()
        elif action == "preview":
            self.show_frames()
            self.preview_status.setText("Три кадра готовы. Проверьте их перед рендером.")
            self.tabs.setCurrentIndex(2)
        elif action == "render":
            self.task_status.setText("Рендер завершён. Проверка QC пройдена.")
            if self.settings["results"] and QMessageBox.question(self, "Результаты",
                    "Скопировать проверенные результаты в выбранную папку?") == QMessageBox.StandardButton.Yes:
                self.start_request("export", {"project": str(self.project), "root": self.settings["results"]})
        elif action == "update-download":
            self.install_update(data.get("installer"))
        elif wb_dialog:
            wb_dialog.complete(action, data)
        self.refresh_controls()

    def cancel_worker(self):
        if self.worker:
            if self.worker_action in ("import", "export"):
                self.warning("Копирование нельзя прерывать посередине. Дождитесь завершения.")
                return
            if QMessageBox.question(self, "Остановить", "Прервать текущую операцию?") == QMessageBox.StandardButton.Yes:
                self.cancelled = True
                self.worker.kill()

    def show_settings(self):
        if not self.require_idle(False):
            return
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            self.settings = dialog.value
            self.apply_interface_scale(self.settings["ui_scale"])
            self.refresh_projects(self.project)

    def show_wb(self):
        if not self.require_idle(False):
            return
        self.wb_dialog = WildberriesDialog(self)
        try:
            self.wb_dialog.exec()
        finally:
            self.wb_dialog.deleteLater()
            self.wb_dialog = None

    def about(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("О программе")
        dialog.setMinimumWidth(400)
        layout = QVBoxLayout(dialog)
        brand = QLabel("Magic Svet® Lab")
        brand.setObjectName("brand")
        layout.addWidget(brand)
        version = QLabel("Версия " + core.VERSION)
        version.setObjectName("subtitle")
        layout.addWidget(version)
        description = QLabel("Студия видеомонтажа и звука.")
        description.setWordWrap(True)
        layout.addWidget(description)
        actions = QHBoxLayout()
        actions.addWidget(button("Проверить обновления", lambda: dialog.done(2), True))
        actions.addWidget(button("Закрыть", dialog.reject))
        layout.addLayout(actions)
        if dialog.exec() == 2:
            self.check_updates(True)

    def check_updates(self, manual):
        if self.check_process:
            self.manual_update = self.manual_update or manual
            if manual:
                QMessageBox.information(self, "Обновления", "Проверка уже выполняется в фоне.")
            return
        self.manual_update = manual
        self.check_process = QProcess(self)
        process = self.check_process
        process.setProcessEnvironment(self.worker_environment())
        process.finished.connect(lambda code, status: self.finish_check(process, code))
        process.errorOccurred.connect(lambda error: self.finish_check(process, 1)
                                      if error == QProcess.ProcessError.FailedToStart else None)
        command = core.engine_command("update-check", self.settings["projects"])
        process.start(command[0], command[1:])

    def finish_check(self, process, code):
        if process is not self.check_process:
            return
        self.check_process = None
        data = {}
        for raw in bytes(process.readAllStandardOutput()).splitlines():
            try:
                data.update(json.loads(raw))
            except ValueError:
                pass
        process.deleteLater()
        if code:
            if self.manual_update:
                self.warning(data.get("error", "Не удалось проверить обновления."))
            return
        info = data.get("update")
        if not info:
            if self.manual_update:
                QMessageBox.information(self, "Обновления", "Новых стабильных релизов пока нет. Можно продолжать работу.")
            return
        self.pending_update = info
        self.offer_pending()

    def offer_pending(self):
        if not self.pending_update or self.worker or self.chat.busy:
            return
        if QApplication.activeModalWidget():
            QTimer.singleShot(250, self.offer_pending)
            return
        info, self.pending_update = self.pending_update, None
        self.handle_update(info)

    def handle_update(self, info):
        if not info:
            if self.manual_update:
                QMessageBox.information(self, "Обновления", "Новой стабильной версии нет.")
            return
        self.update_info = info
        box = QMessageBox(self)
        box.setWindowTitle("Обновление")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("Доступна версия " + info["tag"] + ". Подпись манифеста проверена.")
        box.setDetailedText(info["notes"])
        box.setInformativeText("Скачать установщик? Приложение не установит его без второго подтверждения.")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.start_request("update-download", info)

    def install_update(self, path):
        if not path or not self.require_idle(False):
            return
        if QMessageBox.question(self, "Установить обновление?",
                                "Установщик проверен. Приложение закроется. Проекты и настройки останутся вне установки.") != QMessageBox.StandardButton.Yes:
            return
        try:
            from desktop_updates import verified_installer
            installer = verified_installer(self.update_info, path)
            subprocess.Popen([str(installer)], close_fds=True)
            self.close()
        except Exception as exc:
            self.warning("Не удалось запустить установщик: " + str(exc))

    def closeEvent(self, event):
        if self.worker or self.chat.busy:
            self.warning("Сначала завершите или отмените текущую операцию.")
            event.ignore()
        else:
            if self.check_process:
                process, self.check_process = self.check_process, None
                process.kill()
                process.waitForFinished(3000)
            self.save_window_state()
            event.accept()


def main():
    application = QApplication(sys.argv)
    application.setApplicationName("Magic Svet Lab")
    application.setWindowIcon(app_icon())
    application.setStyle("Fusion")
    install_russian_translation(application)
    if os.name == "nt" and "Segoe UI" not in QFontDatabase.families():
        font_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for name in ("segoeui.ttf", "segoeuib.ttf", "segoeuisl.ttf"):
            if (font_dir / name).is_file():
                QFontDatabase.addApplicationFont(str(font_dir / name))
    application.setStyleSheet(STYLE)
    try:
        directory = core.data_dir()
        directory.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(directory / "application.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            QMessageBox.warning(None, "Magic Svet® Lab", "Другой экземпляр приложения уже работает.")
            return 1
        window = MainWindow()
    except (ValueError, OSError) as exc:
        QMessageBox.critical(None, "Magic Svet® Lab", "Не удалось открыть приложение: " + str(exc))
        return 1
    window.show()
    try:
        return application.exec()
    finally:
        lock.unlock()


def install_russian_translation(application):
    translator = QTranslator(application)
    translations = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load("qtbase_ru", translations):
        application.installTranslator(translator)
        application.russian_translator = translator


if __name__ == "__main__":
    sys.exit(main())
