"""Streaming Anthropic-compatible Messages API with two constrained tools."""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

import desktop_core as core
from desktop_stream import StreamDecoder

SYSTEM = (
    "Вы — технический режиссёр Magic Svet® Lab. Отвечайте по-русски, кратко, Markdown. "
    "Сначала анализ исходников, уточнение таймингов, положения свечи и звука; "
    "предложите план, дождитесь подтверждения, затем три кадра, затем отдельное "
    "подтверждение рендера. Вы не запускаете команды, не меняете файлы и не рендерите. "
    "Используйте только доступные инструменты; предложения применяет пользователь. "
    "Не обещайте медицинские эффекты или доказанное изменение мозговых ритмов. "
    "Обычный выпуск: 1800 с, 15 с финала, 3 фазы, 10–12 с переходы, -14 LUFS, -1 dBTP. "
    "Если это тест на 18 секунд, объясните проверку без платных запросов; не меняйте его на 30 минут. "
    "Не спрашивайте руну, ботанический состав, артикул или рекламные сведения. "
    "Не запрашивайте ключи или оригиналы медиа."
)
TOOLS = [
    {"name": "get_project_context", "description": "Получить разрешённые числовые метаданные исходников.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "propose_edit", "description": "Предложить изменение только разрешённых параметров монтажа.",
     "input_schema": {"type": "object", "properties": {"changes": {
         "type": "object", "properties": {
             **{name: {"type": "number"} for name in core.EDITABLE - {"blend", "heartbeat_auto"}},
             "blend": {"type": "string", "enum": ["screen", "lighten"]},
             "heartbeat_auto": {"type": "boolean"}},
         "additionalProperties": False}}, "required": ["changes"], "additionalProperties": False}},
]


class ChatClient(QObject):
    text = Signal(str)
    proposal = Signal(dict)
    done = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        self.reply = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(lambda: self.cancel("Тайм-аут ответа API."))

    @property
    def busy(self):
        return self.reply is not None

    def start(self, settings, messages, project, share_metadata):
        if self.busy:
            raise RuntimeError("Запрос уже выполняется.")
        self.base = core.endpoint(settings["endpoint"])
        self.key = core.load_key(self.base)
        self.model = settings["model"]
        self.messages = [{"role": item["role"], "content": item["text"]}
                         for item in messages[-40:] if item["role"] in ("user", "assistant") and item["text"]]
        if self.messages and self.messages[0]["role"] == "assistant":
            self.messages.pop(0)
        self.project = project
        self.share_metadata = share_metadata
        self.rounds = 0
        self._send()

    def _send(self):
        self.decoder = StreamDecoder()
        self.rounds += 1
        request = QNetworkRequest(QUrl(self.base + "/v1/messages"))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setRawHeader(b"Authorization", ("Bearer " + self.key).encode())
        request.setRawHeader(b"anthropic-version", b"2023-06-01")
        body = {"model": self.model, "max_tokens": 4096, "stream": True, "system": SYSTEM,
                "messages": self.messages}
        if self.project and self.rounds <= 3:
            body["tools"] = TOOLS
        reply = self.manager.post(request, json.dumps(body, ensure_ascii=False).encode())
        self.reply = reply
        reply.readyRead.connect(lambda: self._read(reply))
        reply.finished.connect(lambda: self._finish(reply))
        self.timer.start(90_000)

    def _read(self, reply):
        if reply is not self.reply:
            return
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        chunk = bytes(reply.readAll())
        if code != 200:
            return
        self.timer.start(90_000)
        try:
            for text in self.decoder.feed(chunk):
                self.text.emit(text)
        except (KeyError, TypeError, ValueError):
            self.cancel("Некорректный поток ответа API.")

    def _finish(self, reply):
        if reply is not self.reply:
            return
        self._read(reply)
        if reply is not self.reply:
            return
        self.timer.stop()
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = reply.error()
        self.reply = None
        reply.deleteLater()
        if code != 200 or error != QNetworkReply.NetworkError.NoError or not self.decoder.stop:
            self._done(f"Ошибка API (HTTP {code})" if code and code != 200 else "Ответ API прерван.")
            return
        blocks = list(self.decoder.blocks.values())
        calls = [block for block in blocks if block.get("type") == "tool_use"]
        if not calls:
            self._done("")
            return
        if self.rounds > 3 or len(calls) > 4:
            self._done("Достигнут лимит вызовов инструментов.")
            return
        results = []
        for call in calls:
            try:
                if call["name"] == "get_project_context" and call["input"] == {}:
                    result = core.metadata_summary(self.project) if self.share_metadata else {
                        "status": "Пользователь не разрешил передачу метаданных."}
                elif call["name"] == "propose_edit":
                    changes = call["input"]["changes"]
                    core.proposed_config(self.project, changes)
                    self.proposal.emit(changes)
                    result = {"status": "Предложение показано; изменения не применены."}
                else:
                    result = {"status": "Инструмент не разрешён."}
            except (ValueError, TypeError, KeyError, OSError):
                result = {"status": "Недопустимый запрос."}
            results.append({"type": "tool_result", "tool_use_id": call["id"],
                            "content": json.dumps(result, ensure_ascii=False)})
        self.messages.extend([{"role": "assistant", "content": blocks}, {"role": "user", "content": results}])
        self._send()

    def _done(self, reason):
        self.key = None
        self.timer.stop()
        self.done.emit(reason)

    def cancel(self, reason="Отменено пользователем."):
        if self.reply is None:
            return
        reply, self.reply = self.reply, None
        reply.abort()
        reply.deleteLater()
        self._done(reason)
