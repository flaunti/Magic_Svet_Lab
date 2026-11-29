import json
import os
import unittest
from unittest.mock import Mock, patch

from desktop_stream import StreamDecoder, StreamError

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
    from desktop_chat import ChatClient, history_messages
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    QApplication = None


def event(value):
    return b"data: " + json.dumps(value, ensure_ascii=False).encode() + b"\n\n"


class StreamingTests(unittest.TestCase):
    def test_split_utf8_and_text(self):
        stream = StreamDecoder()
        data = event({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
        data += event({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Привет"}})
        data += event({"type": "message_stop"})
        text = []
        for byte in data:
            text.extend(stream.feed(bytes([byte])))
        self.assertEqual("".join(text), "Привет")
        self.assertTrue(stream.stop)

    def test_tool_json(self):
        stream = StreamDecoder()
        stream.feed(event({"type": "content_block_start", "index": 0, "content_block": {
            "type": "tool_use", "id": "test", "name": "propose_edit", "input": {}}}))
        for chunk in ('{"changes":', '{"candle_x":0.4}}'):
            stream.feed(event({"type": "content_block_delta", "index": 0, "delta": {
                "type": "input_json_delta", "partial_json": chunk}}))
        stream.feed(event({"type": "content_block_stop", "index": 0}))
        self.assertEqual(stream.blocks[0]["input"], {"changes": {"candle_x": 0.4}})

    def test_empty_tool_arguments_and_thinking_signature(self):
        stream = StreamDecoder()
        data = event({"type": "content_block_start", "index": 0,
                      "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
        data += event({"type": "content_block_delta", "index": 0,
                       "delta": {"type": "thinking_delta", "thinking": "internal"}})
        data += event({"type": "content_block_delta", "index": 0,
                       "delta": {"type": "signature_delta", "signature": "fixture"}})
        data += event({"type": "content_block_stop", "index": 0})
        data += event({"type": "content_block_start", "index": 1,
                       "content_block": {"type": "tool_use", "name": "get_project_context", "id": "tool-test", "input": {}}})
        data += event({"type": "content_block_delta", "index": 1,
                       "delta": {"type": "input_json_delta", "partial_json": ""}})
        data += event({"type": "content_block_stop", "index": 1})
        data += event({"type": "message_delta", "delta": {"stop_reason": "tool_use"}})
        data += event({"type": "message_stop"})
        self.assertEqual(stream.feed(data), [])
        self.assertTrue(stream.stop)
        self.assertEqual(stream.blocks[1]["input"], {})
        self.assertEqual(stream.blocks[0]["signature"], "fixture")
        self.assertEqual(stream.blocks[0]["thinking"], "internal")

    def test_multiline_sse_and_gateway_without_blank_lines(self):
        stream = StreamDecoder()
        raw = (b"event: content_block_start\r\n"
               b'data: {"type":"content_block_start","index":0,\r\n'
               b'data: "content_block":{"type":"text","text":""}}\r\n\r\n'
               b'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"OK"}}\n'
               b'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}\n'
               b"data: [DONE]")
        self.assertEqual(stream.feed(raw) + stream.finish(), ["OK"])
        self.assertTrue(stream.stop)

    def test_incomplete_tool_fails_without_applying(self):
        stream = StreamDecoder()
        stream.feed(event({"type": "content_block_start", "index": 0,
                           "content_block": {"type": "tool_use", "id": "test", "name": "propose_edit", "input": {}}}))
        stream.feed(event({"type": "content_block_delta", "index": 0,
                           "delta": {"type": "input_json_delta", "partial_json": '{"changes":'}}))
        with self.assertRaisesRegex(StreamError, "Действие не выполнено"):
            stream.feed(event({"type": "content_block_stop", "index": 0}))
        self.assertFalse(stream.stop)

    def test_json_response_if_stream_not_honored(self):
        stream = StreamDecoder()
        self.assertEqual(stream.complete_json(json.dumps({"type": "message", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "Готово"}]}).encode()), ["Готово"])
        self.assertTrue(stream.stop)


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class ChatTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.application = QApplication.instance() or QApplication([])

    def make_reply(self, data, content_type="text/event-stream"):
        reply = Mock()
        reply.attribute.return_value = 200
        reply.header.return_value = content_type
        reply.error.return_value = QNetworkReply.NetworkError.NoError
        reply.readAll.side_effect = [data, b""]
        return reply

    def test_realistic_two_round_tool_stream(self):
        start = event({"type": "content_block_start", "index": 0,
                       "content_block": {"type": "text", "text": "Проверю."}})
        start += event({"type": "content_block_stop", "index": 0})
        start += event({"type": "content_block_start", "index": 1,
                       "content_block": {"type": "tool_use", "id": "tool-test", "name": "get_project_context", "input": {}}})
        start += event({"type": "content_block_delta", "index": 1,
                       "delta": {"type": "input_json_delta", "partial_json": ""}})
        start += event({"type": "content_block_stop", "index": 1})
        start += event({"type": "message_delta", "delta": {"stop_reason": "tool_use"}})
        start += event({"type": "message_stop"})
        final = event({"type": "content_block_start", "index": 0,
                       "content_block": {"type": "text", "text": "Готово."}})
        final += event({"type": "content_block_stop", "index": 0})
        final += event({"type": "message_delta", "delta": {"stop_reason": "end_turn"}})
        final += event({"type": "message_stop"})
        first, second = self.make_reply(start), self.make_reply(final)
        chat = ChatClient()
        texts, outcomes = [], []
        chat.text.connect(texts.append)
        chat.done.connect(outcomes.append)
        settings = {"endpoint": "https://api.proxyapi.ru", "model": "test-model"}
        with patch("desktop_chat.core.load_key", return_value="test-key"), patch(
                "desktop_chat.core.metadata_summary", return_value={"duration": 18}) as context, patch.object(
                chat.manager, "post", side_effect=[first, second]) as post:
            chat.start(settings, [{"role": "user", "text": "Тест"}], "private-project", True)
            chat._read(first)
            chat._finish(first)
            self.assertIs(chat.reply, second)
            self.assertEqual(post.call_count, 2)
            followup = json.loads(bytes(post.call_args.args[1]))
            self.assertEqual(followup["messages"][-1]["content"][0]["tool_use_id"], "tool-test")
            self.assertNotIn("private-project", json.dumps(followup))
            context.assert_called_once()
            chat._read(second)
            chat._finish(second)
        self.assertEqual(texts, ["Проверю.", "Готово."])
        self.assertEqual(outcomes, [""])
        self.assertFalse(chat.busy)

    def test_metadata_not_advertised_without_consent_and_error_history_filtered(self):
        chat = ChatClient()
        reply = self.make_reply(b"")
        messages = [{"role": "user", "text": "Вопрос"}, {"role": "assistant", "text": "Ошибка", "error": "сбой"},
                    {"role": "assistant", "text": "Часть\n\n_Некорректный поток ответа API._"},
                    {"role": "user", "text": "Ещё вопрос"}]
        self.assertEqual(history_messages(messages), [{"role": "user", "content": "Вопрос"},
                                                       {"role": "user", "content": "Ещё вопрос"}])
        with patch("desktop_chat.core.load_key", return_value="test-key"), patch.object(
                chat.manager, "post", return_value=reply) as post:
            chat.start({"endpoint": "https://api.proxyapi.ru", "model": "test-model"}, messages, "project", False)
            body = json.loads(bytes(post.call_args.args[1]))
            self.assertEqual([tool["name"] for tool in body["tools"]], ["propose_edit"])
            chat.cancel()

    def test_transport_accepts_complete_json_response(self):
        chat = ChatClient()
        texts, outcomes = [], []
        chat.text.connect(texts.append)
        chat.done.connect(outcomes.append)
        reply = self.make_reply(json.dumps({"type": "message", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "Ответ"}]}).encode(), "application/json")
        with patch("desktop_chat.core.load_key", return_value="test-key"), patch.object(
                chat.manager, "post", return_value=reply):
            chat.start({"endpoint": "https://api.proxyapi.ru", "model": "test-model"},
                       [{"role": "user", "text": "Вопрос"}], None, False)
            chat._read(reply)
            chat._finish(reply)
        self.assertEqual(texts, ["Ответ"])
        self.assertEqual(outcomes, [""])

if __name__ == "__main__":
    unittest.main()
