import json
import unittest

from desktop_stream import StreamDecoder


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


if __name__ == "__main__":
    unittest.main()
