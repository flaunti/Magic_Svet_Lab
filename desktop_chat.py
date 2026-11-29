"""Streaming Anthropic-compatible Messages API with two constrained tools."""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

import desktop_core as core
from desktop_stream import StreamDecoder, StreamError

SYSTEM = (
    "Вы — помощник по монтажу Magic Svet® Lab. Отвечайте по-русски, по делу, без вступлений, "
    "повторения вопроса и описаний собственных действий. Для простого вопроса ответьте сразу. "
    "При планировании монтажа уточните исходники, тайминги, свечу и звук; план, кадры и рендер "
    "утверждает пользователь. Вы не запускаете команды, не меняете файлы и не рендерите. "
    "Вызывайте инструмент только если он действительно нужен и доступен. "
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

LEGACY_ERRORS = ("Некорректный поток ответа API.", "Ответ API прерван.", "Отменено пользователем.",
                 "Тайм-аут ответа API.", "Достигнут лимит вызовов инструментов.")


def history_messages(messages):
    result = []
    for item in messages[-40:]:
        role, text = item.get("role"), item.get("text")
        if role not in ("user", "assistant") or not isinstance(text, str) or not text.strip():
            continue
        if role == "assistant" and (item.get("error") or any(
                text.rstrip().endswith("\n\n_" + reason + "_") for reason in LEGACY_ERRORS)):
            continue
        result.append({"role": role, "content": text})
    while result and result[0]["role"] == "assistant":
        result.pop(0)
    return result


def api_error(code):
    if code in (401, 403):
        return "Проверьте API-ключ и доступ к модели."
    if code == 429:
        return "Лимит запросов или средств API. Попробуйте позже."
    if code == 400:
        return "API отклонил запрос. Проверьте выбранную модель."
    if code == 404:
        return "Модель или адрес API недоступны."
    if code and code >= 500:
        return "API временно недоступен. Попробуйте позже."
    return f"Ошибка API (HTTP {code})." if code else "Не удалось подключиться к API."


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
        self.messages = history_messages(messages)
        self.project = project
        self.share_metadata = share_metadata
        self.rounds = 0
        self._send()

    def _send(self):
        self.decoder = StreamDecoder()
        self.response_format = None
        self.response_json = bytearray()
        self.rounds += 1
        request = QNetworkRequest(QUrl(self.base + "/v1/messages"))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setRawHeader(b"Accept", b"text/event-stream, application/json")
        request.setRawHeader(b"Authorization", ("Bearer " + self.key).encode())
        request.setRawHeader(b"anthropic-version", b"2023-06-01")
        body = {"model": self.model, "max_tokens": 2048, "stream": True, "system": SYSTEM,
                "messages": self.messages}
        if self.project and self.rounds <= 3:
            body["tools"] = [tool for tool in TOOLS if self.share_metadata or tool["name"] != "get_project_context"]
        reply = self.manager.post(request, json.dumps(body, ensure_ascii=False).encode())
        self.reply = reply
        reply.readyRead.connect(lambda: self._read(reply))
        reply.finished.connect(lambda: self._finish(reply))
        self.timer.start(90_000)

    def _read(self, reply):
        if reply is not self.reply:
            return
        code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if code is None:
            return
        chunk = bytes(reply.readAll())
        if code != 200:
            return
        self.timer.start(90_000)
        try:
            if not chunk:
                return
            if self.response_format is None:
                content_type = str(reply.header(QNetworkRequest.KnownHeaders.ContentTypeHeader) or "")
                looks_like_sse = chunk.lstrip().startswith((b"data:", b"event:", b":"))
                self.response_format = "json" if "application/json" in content_type.lower() and not looks_like_sse else "sse"
            if self.response_format == "json":
                self.response_json.extend(chunk)
                if len(self.response_json) > self.decoder.LIMIT:
                    raise StreamError("API прислал слишком большой ответ.")
                return
            for text in self.decoder.feed(chunk):
                self.text.emit(text)
        except StreamError as exc:
            self.cancel(str(exc))
        except (KeyError, TypeError, ValueError):
            self.cancel("Не удалось разобрать ответ API. Повторите запрос при необходимости.")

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
        if code != 200 or error != QNetworkReply.NetworkError.NoError:
            self._done(api_error(code) if code != 200 else "Соединение с API прервано.")
            return
        try:
            tail = self.decoder.complete_json(bytes(self.response_json)) if self.response_format == "json" else self.decoder.finish()
            for text in tail:
                self.text.emit(text)
        except StreamError as exc:
            self._done(str(exc))
            return
        if not self.decoder.stop:
            self._done("API прервал ответ до завершения. Повторите запрос при необходимости.")
            return
        blocks = [self.decoder.blocks[index] for index in sorted(self.decoder.blocks)]
        calls = [block for block in blocks if block.get("type") == "tool_use"]
        if not calls:
            self._done("Ответ достиг ограничения длины." if self.decoder.stop_reason == "max_tokens" else "")
            return
        if self.decoder.stop_reason == "max_tokens":
            self._done("Ответ достиг ограничения длины. Инструмент не выполнен.")
            return
        if self.rounds > 3 or len(calls) > 4 or not self.project:
            self._done("Достигнут лимит вызовов инструментов.")
            return
        if any(not isinstance(call.get("id"), str) or not call["id"] or not isinstance(call.get("input"), dict)
               for call in calls):
            self._done("API вернул неполный вызов инструмента. Действие не выполнено.")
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
