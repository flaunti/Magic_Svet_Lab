"""Decode Anthropic Messages SSE without depending on the GUI transport."""
import json


class StreamError(ValueError):
    pass


class StreamDecoder:
    LIMIT = 2_000_000

    def __init__(self):
        self.buffer = b""
        self.data = []
        self.data_size = 0
        self.blocks = {}
        self.fragments = {}
        self.stop = False
        self.stop_reason = None

    def feed(self, chunk):
        self.buffer += chunk
        events = []
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            events.extend(self._line(line.rstrip(b"\r")))
        if len(self.buffer) > self.LIMIT:
            raise StreamError("API прислал слишком большой фрагмент ответа.")
        return events

    def _line(self, line):
        line = line.removeprefix(b"\xef\xbb\xbf")
        if not line:
            return self._dispatch()
        if line.startswith(b"event:") and self.data:
            return self._dispatch()
        if line.startswith(b"data:"):
            part = line[5:].removeprefix(b" ")
            events = []
            if self.data and (part.lstrip().startswith(b"{") or part.strip() == b"[DONE]"):
                try:
                    complete = json.loads(b"\n".join(self.data))
                except (ValueError, UnicodeError):
                    complete = None
                if isinstance(complete, dict):
                    events.extend(self._dispatch())
            self.data_size += len(part)
            if self.data_size > self.LIMIT:
                raise StreamError("API прислал слишком большое событие.")
            self.data.append(part)
            return events
        return []

    def _dispatch(self):
        if not self.data:
            return []
        raw = b"\n".join(self.data).strip()
        self.data = []
        self.data_size = 0
        if not raw or raw == b"[DONE]":
            if raw == b"[DONE]" and self.stop_reason and not self.fragments:
                self.stop = True
            return []
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise StreamError("API прислал повреждённое событие SSE.") from None
        if not isinstance(value, dict):
            raise StreamError("API прислал неизвестный формат события.")
        return self._event(value)

    def _event(self, value):
        kind, index = value.get("type"), value.get("index")
        if kind == "content_block_start":
            content = value.get("content_block")
            if not isinstance(index, int) or index < 0 or not isinstance(content, dict):
                raise StreamError("API прислал некорректное начало блока.")
            block = dict(content)
            self.blocks[index] = block
            if block.get("type") == "text":
                text = block.get("text", "")
                if not isinstance(text, str):
                    raise StreamError("API прислал некорректный текст.")
                return [text] if text else []
        elif kind == "content_block_delta":
            delta = value.get("delta")
            if not isinstance(delta, dict):
                raise StreamError("API прислал некорректное продолжение блока.")
            delta_type = delta.get("type")
            block = self.blocks.get(index)
            if delta_type not in ("text_delta", "input_json_delta", "thinking_delta", "signature_delta", "citations_delta"):
                return []
            if block is None:
                raise StreamError("API прислал фрагмент без начала блока.")
            if delta_type == "input_json_delta":
                partial = delta.get("partial_json", "")
                if not isinstance(partial, str):
                    raise StreamError("API прислал некорректные аргументы инструмента.")
                if partial.strip() or index in self.fragments:
                    self.fragments[index] = self.fragments.get(index, "") + partial
                    if len(self.fragments[index]) > self.LIMIT:
                        raise StreamError("Аргументы инструмента слишком велики.")
            elif delta_type == "citations_delta":
                if isinstance(delta.get("citation"), dict):
                    block.setdefault("citations", []).append(delta["citation"])
            else:
                field = {"text_delta": "text", "thinking_delta": "thinking", "signature_delta": "signature"}[delta_type]
                part = delta.get(field, "")
                if not isinstance(part, str):
                    raise StreamError("API прислал некорректное продолжение текста.")
                block[field] = block.get(field, "") + part
                if delta_type == "text_delta" and part:
                    return [part]
        elif kind == "content_block_stop":
            block = self.blocks.get(index)
            if block is None:
                return []
            partial = self.fragments.pop(index, "")
            if block.get("type") in ("tool_use", "server_tool_use"):
                if partial.strip():
                    try:
                        block["input"] = json.loads(partial)
                    except ValueError:
                        raise StreamError("API не завершил аргументы инструмента. Действие не выполнено.") from None
                if not isinstance(block.get("input", {}), dict):
                    raise StreamError("API прислал неверные аргументы инструмента. Действие не выполнено.")
                block.setdefault("input", {})
        elif kind == "message_delta":
            delta = value.get("delta", {})
            if isinstance(delta, dict) and isinstance(delta.get("stop_reason"), str):
                self.stop_reason = delta["stop_reason"]
        elif kind == "message_stop":
            if self.fragments:
                raise StreamError("API завершил ответ с незакрытым вызовом инструмента.")
            self.stop = True
        elif kind == "error":
            error = value.get("error", {})
            reason = error.get("type") if isinstance(error, dict) else None
            messages = {"overloaded_error": "API перегружен. Попробуйте позже.",
                        "rate_limit_error": "Достигнут лимит запросов API.",
                        "authentication_error": "Проверьте API-ключ.",
                        "permission_error": "Нет доступа к этой модели."}
            raise StreamError(messages.get(reason, "Провайдер сообщил об ошибке во время ответа."))
        return []

    def finish(self):
        events = []
        if self.buffer:
            events.extend(self._line(self.buffer.rstrip(b"\r")))
            self.buffer = b""
        events.extend(self._dispatch())
        return events

    def complete_json(self, raw):
        try:
            value = json.loads(raw)
            content = value["content"]
            if value.get("type") != "message" or not isinstance(content, list):
                raise ValueError
            for index, block in enumerate(content):
                if not isinstance(block, dict):
                    raise ValueError
                self.blocks[index] = block
            self.stop_reason = value.get("stop_reason")
            self.stop = True
            return [block["text"] for block in content if block.get("type") == "text" and isinstance(block.get("text"), str)]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise StreamError("API вернул неизвестный формат ответа.") from None
