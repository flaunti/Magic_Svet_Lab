"""Magic Svet® Lab — Desktop Edition."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import desktop_core as core

if len(sys.argv) > 1 and sys.argv[1] == "--console-engine":
    import lab
    bundled = core.runtime_path() / "ffmpeg"
    if bundled.is_dir():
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
    try:
        desktop_worker.main(sys.argv[2], sys.argv[3])
    except Exception as exc:
        desktop_worker.event(error=str(exc) or type(exc).__name__)
        sys.exit(1)
    sys.exit(0)

from PySide6.QtCore import QLockFile, QProcess, QProcessEnvironment, Qt, QTimer, QUrl
from PySide6.QtGui import QFontDatabase, QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem, QTextBrowser,
    QVBoxLayout, QWidget,
)

from desktop_chat import ChatClient

STYLE = """
QWidget { background:#191b1e; color:#e9e5df; font-family:'Segoe UI'; font-size:13px; }
QMainWindow, QSplitter { background:#141619; }
QFrame#panel, QTabWidget::pane { background:#202327; border:1px solid #30343a; border-radius:10px; }
QLabel#brand { color:#d4b980; font-size:21px; font-weight:600; }
QLabel#subtitle { color:#9e9c96; font-size:12px; }
QLabel#section { color:#d4b980; font-weight:600; font-size:14px; }
QPushButton { background:#2b2e33; border:1px solid #42454a; padding:8px 12px; border-radius:6px; }
QPushButton:hover { background:#393b40; border-color:#b49a65; }
QPushButton:disabled { color:#727476; border-color:#303338; }
QPushButton#primary { background:#d2b477; color:#1d1e20; border:0; font-weight:600; }
QPushButton#primary:disabled { background:#554a36; color:#a8a29a; }
QListWidget, QTableWidget, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextBrowser {
    background:#202327; border:1px solid #34373b; border-radius:6px; padding:5px; selection-background-color:#584e37; }
QHeaderView::section { background:#272a2f; color:#c2b9a7; padding:5px; border:0; }
QTabBar::tab { padding:9px 12px; background:#202327; color:#aaa9a4; }
QTabBar::tab:selected { color:#e3c58a; border-bottom:2px solid #c3a66e; }
QProgressBar { background:#26292c; border:0; border-radius:5px; text-align:center; }
QProgressBar::chunk { background:#a88e59; border-radius:5px; }
QSplitter::handle { background:#15171a; }
QScrollBar:vertical { background:#202327; width:10px; margin:0; }
QScrollBar::handle:vertical { background:#55585c; min-height:24px; border-radius:4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QCheckBox::indicator { width:15px; height:15px; border:1px solid #77736b; border-radius:3px; background:#242629; }
QCheckBox::indicator:checked { background:#d2b477; border-color:#d2b477; }
"""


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


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки")
        self.resize(640, 350)
        self.value = dict(settings)
        form = QFormLayout(self)
        self.inputs = {}
        for field, label in (("projects", "Папка проектов"), ("results", "Папка копий результатов")):
            edit = QLineEdit(settings[field])
            row = QHBoxLayout()
            row.addWidget(edit)
            row.addWidget(button("Выбрать…", lambda _, e=edit: self.choose(e)))
            form.addRow(label, row)
            self.inputs[field] = edit
        for field, label in (("endpoint", "Адрес Messages API"), ("model", "Модель")):
            edit = QLineEdit(settings[field])
            form.addRow(label, edit)
            self.inputs[field] = edit
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Пусто — не менять сохранённый ключ")
        form.addRow("API-ключ", self.key)
        self.auto = QCheckBox("Проверять обновления при запуске")
        self.auto.setChecked(settings["check_updates"])
        form.addRow(self.auto)
        note = QLabel("Ключ шифруется DPAPI для текущего пользователя и привязан к адресу API. "
                      "Текст чата отправляется выбранному провайдеру; оригиналы медиа — никогда.")
        note.setWordWrap(True)
        form.addRow(note)
        form.addRow(button("Удалить ключ этого API", self.forget),
                    button("Сохранить", self.save, True))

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
            self.value["check_updates"] = self.auto.isChecked()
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
        for key, label in (
            ("duration", "Хронометраж, с"), ("outro", "Финал, с"),
            ("width", "Ширина, px"), ("height", "Высота, px"), ("fps", "FPS"),
            ("cut1", "Переход 1, с"), ("cut2", "Переход 2, с"), ("transition", "Длительность перехода, с"),
            ("candle_width", "Ширина свечи, %"), ("candle_x", "Центр свечи X, %"),
            ("candle_y", "Низ свечи Y, %"), ("peak", "Пик зума, % времени"),
            ("zoom", "Масштаб зума, %"), ("glow", "Рефлекс, %"),
            ("nature_volume", "Природа, %"), ("fire_volume", "Огонь, %"),
            ("heartbeat_volume", "Пульс, %"), ("blend", "Наложение"),
            ("encoder", "Кодировщик"), ("heartbeat_auto", "Синтезировать пульс"),
            ("protocol", "Номер протокола"), ("rune", "Руна"),
            ("botanicals", "Ботанический состав"), ("wb_article", "Артикул WB"),
        ):
            if key in ("blend", "encoder"):
                widget = QComboBox()
                widget.addItems(["screen", "lighten"] if key == "blend" else ["auto", "libx264", "h264_nvenc"])
            elif key == "heartbeat_auto":
                widget = QCheckBox()
            elif key in ("protocol", "rune", "botanicals", "wb_article"):
                widget = QLineEdit()
            elif key in ("width", "height", "fps"):
                widget = QSpinBox()
                widget.setRange(1, 8192 if key != "fps" else 120)
            else:
                widget = QDoubleSpinBox()
                widget.setDecimals(4)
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
        values = dict(value, cut1=value["phase_cuts"][0], cut2=value["phase_cuts"][1])
        for key, widget in self.fields.items():
            item = values[key]
            if isinstance(widget, QComboBox):
                widget.setCurrentText(item)
            elif isinstance(widget, QCheckBox):
                widget.setChecked(item)
            elif isinstance(widget, QLineEdit):
                widget.setText(str(item))
            else:
                widget.setValue(item * 100 if key in self.percent else item)

    def value(self):
        result = self.base.copy()
        for key, widget in self.fields.items():
            if isinstance(widget, QComboBox):
                item = widget.currentText()
            elif isinstance(widget, QCheckBox):
                item = widget.isChecked()
            elif isinstance(widget, QLineEdit):
                item = widget.text()
            else:
                item = widget.value() / 100 if key in self.percent else widget.value()
            result[key] = item
        result["phase_cuts"] = [result.pop("cut1"), result.pop("cut2")]
        return result


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Magic Svet® Lab · Desktop Edition " + core.VERSION)
        self.resize(1480, 870)
        self.setMinimumSize(1000, 650)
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
        self.chat = ChatClient(self)
        self.chat.text.connect(self.on_chat_text)
        self.chat.proposal.connect(self.on_proposal)
        self.chat.done.connect(self.on_chat_done)
        self.build()
        self.refresh_projects()
        if self.settings["check_updates"]:
            QTimer.singleShot(1200, lambda: self.check_updates(False))

    def build(self):
        main = QWidget()
        outer = QVBoxLayout(main)
        outer.setContentsMargins(18, 15, 18, 14)
        top = QHBoxLayout()
        brand = QLabel("Magic Svet®  /  LAB")
        brand.setObjectName("brand")
        top.addWidget(brand)
        subtitle = QLabel("DESKTOP EDITION  ·  " + core.VERSION)
        subtitle.setObjectName("subtitle")
        top.addWidget(subtitle)
        top.addStretch()
        top.addWidget(button("Настройки", self.show_settings))
        top.addWidget(button("О программе", self.about))
        outer.addLayout(top)
        split = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(split, 1)
        sidebar = QWidget()
        sidebar.setMaximumWidth(285)
        left = QVBoxLayout(sidebar)
        left.addWidget(section("ПРОЕКТЫ"))
        left.addWidget(button("+  Новый проект", lambda: self.new_project(False), True))
        left.addWidget(button("Тестовый выпуск · 18 с", lambda: self.new_project(True)))
        left.addWidget(button("Открыть существующий…", self.open_project))
        self.project_list = QListWidget()
        self.project_list.currentRowChanged.connect(self.select_project)
        left.addWidget(self.project_list, 3)
        left.addWidget(section("СЕССИИ ЧАТА"))
        left.addWidget(button("+  Новая сессия", self.new_session))
        self.session_list = QListWidget()
        self.session_list.currentRowChanged.connect(self.select_session)
        left.addWidget(self.session_list, 2)
        left.addWidget(button("Папка проекта", lambda: self.open_folder(self.project)))
        split.addWidget(sidebar)

        center = QWidget()
        central = QVBoxLayout(center)
        self.chat_title = section("ЧАТ · выберите проект")
        central.addWidget(self.chat_title)
        self.transcript = SafeBrowser()
        self.transcript.setAcceptDrops(False)
        self.transcript.setOpenLinks(False)
        self.transcript.setOpenExternalLinks(False)
        central.addWidget(self.transcript, 1)
        self.share = QCheckBox("Разрешить передачу модели числовой сводки FFprobe для этого запроса")
        self.share.setToolTip("Без названий файлов и путей. Аудио, видео и изображения не отправляются.")
        central.addWidget(self.share)
        self.composer = QPlainTextEdit()
        self.composer.setAcceptDrops(False)
        self.composer.setPlaceholderText("Обсудите монтаж, тайминги, размещение свечи…")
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
        right.setMaximumWidth(515)
        studio = QVBoxLayout(right)
        studio.addWidget(section("МОНТАЖНАЯ ЛАБОРАТОРИЯ"))
        self.tabs = QTabWidget()
        studio.addWidget(self.tabs, 1)
        source = QWidget()
        source_layout = QVBoxLayout(source)
        note = QLabel("Перетащите исходники или выберите файлы/папку. Назначения можно изменить перед копированием.")
        note.setWordWrap(True)
        source_layout.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setAcceptDrops(False)
        self.table.setHorizontalHeaderLabels(["Файл", "FFprobe", "Роль"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        source_layout.addWidget(self.table, 1)
        source_layout.addWidget(button("Подтвердить распределение и копировать", self.import_sources, True))
        source_layout.addWidget(button("Анализ проекта · FFprobe", self.analyze))
        source_layout.addWidget(button("Показать сводку анализа", self.show_analysis))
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
        preview_layout.addWidget(button("Создать 3 контрольных кадра", self.preview, True))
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
            label = QLabel("Нет кадра")
            label.setMinimumHeight(190)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setToolTip("Двойной щелчок — увеличить")
            label.mouseDoubleClickEvent = lambda event, frame=key: self.view_frame(frame)
            self.images.append(label)
            frame_layout.addWidget(label)
        scroll.setWidget(frames)
        preview_layout.addWidget(scroll, 1)
        preview_layout.addWidget(button("Утвердить кадры и запустить рендер", self.render, True))
        preview_layout.addWidget(button("Открыть результаты", self.open_results))
        preview_layout.addWidget(button("Копировать в папку результатов", self.export))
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
        split.setSizes([245, 740, 455])
        split.setStretchFactor(1, 3)
        self.setCentralWidget(main)
        self.refresh_controls()

    def refresh_controls(self):
        busy = bool(self.worker or self.chat.busy)
        self.project_list.setEnabled(not busy)
        self.session_list.setEnabled(not busy)
        self.send_button.setEnabled(bool(self.project and self.session and not busy))
        self.stop_chat.setEnabled(self.chat.busy)
        self.cancel_operation.setEnabled(self.worker is not None)
        if not busy and self.pending_update:
            QTimer.singleShot(0, self.offer_pending)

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

    def new_project(self, demo):
        if not self.require_idle(False):
            return
        name, okay = QInputDialog.getText(self, "Новый выпуск", "Имя папки проекта:")
        if okay:
            try:
                path = core.project_path(self.settings["projects"], name)
                if path.exists():
                    raise FileExistsError("Проект уже существует; данные не перезаписаны.")
                self.new_path = path
                self.start_worker("demo" if demo else "init", path)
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
        text = "\n\n".join(("### Вы" if item["role"] == "user" else "### Magic Svet® Lab") +
                           "\n\n" + item["text"] for item in messages)
        if not text:
            text = "### Здравствуйте.\n\nНачните с исходников и локального анализа. Затем согласуем план монтажа и три контрольных кадра."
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
        try:
            self.chat.start(self.settings, messages, self.project, self.share.isChecked())
        except Exception as exc:
            messages.pop()
            self.warning(exc)
            return
        if len(messages) == 1:
            self.session["title"] = text[:45].replace("\n", " ")
            self.refresh_sessions()
        messages.append({"role": "assistant", "text": ""})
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
            self.session["messages"][-1]["text"] += "\n\n_" + reason + "_"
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
        from desktop_core import SLOTS
        self.table.setRowCount(len(self.rows))
        suggested = core.suggest_slots(self.rows)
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
            for slot, title in SLOTS.items():
                if core.compatible(path, info, slot):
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
        paths = sorted((self.project / "input").iterdir())
        self.source_status.setText("В проекте: " + (", ".join(p.name for p in paths) or "нет исходников"))

    def save_config(self):
        if not self.require_idle():
            return
        try:
            value = self.configuration.value()
            core.save_config(self.project, value)
            self.show_frames()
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
        if QMessageBox.question(self, "Подтверждение плана",
                                "План, тайминги и положение свечи согласованы? Создать три контрольных кадра?") == QMessageBox.StandardButton.Yes:
            self.start_worker("preview", self.project)

    def show_frames(self):
        current = bool(self.project and core.preview_current(self.project))
        self.preview_status.setText("Кадры актуальны. Проверьте посадку свечи и пламя."
                                    if current else "Нет актуальных кадров. После изменения параметров или исходников создайте новые.")
        for label, name in zip(self.images, ("start", "peak", "end")):
            path = self.project / "output" / f"preview_{name}.jpg" if self.project else None
            if path and path.is_file():
                pixmap = QPixmap(str(path))
                label.setPixmap(pixmap.scaled(335, 190, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
            else:
                label.clear()
                label.setText("Нет кадра")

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
        if path and Path(path).is_dir():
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
        runtime = core.runtime_path()
        bundled = runtime / "ffmpeg"
        if bundled.is_dir():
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
        if self.cancelled:
            self.task_status.setText("Операция отменена. Исходники не изменены.")
            self.progress.setValue(0)
            return
        if code or status != QProcess.ExitStatus.NormalExit:
            self.progress.setValue(0)
            message = data.get("error", "Операция завершилась с ошибкой.")
            self.task_status.setText(str(message)[:250])
            self.warning(message)
            return
        self.progress.setValue(100)
        if action in ("init", "demo"):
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
            self.refresh_projects(self.project)

    def about(self):
        box = QMessageBox(self)
        box.setWindowTitle("О программе")
        box.setText("Magic Svet® Lab · Desktop Edition " + core.VERSION)
        box.setInformativeText("Локальный монтаж FFmpeg. Обновления только из стабильных GitHub Releases, без автоматических публикаций.")
        check = box.addButton("Проверить обновления", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() == check:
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
                QMessageBox.information(self, "Обновления", "Новой стабильной версии нет.")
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
            event.accept()


def main():
    application = QApplication(sys.argv)
    application.setApplicationName("Magic Svet Lab")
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


if __name__ == "__main__":
    sys.exit(main())
