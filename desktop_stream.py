"""Decode Anthropic SSE independently of the GUI transport."""
import json


class StreamDecoder:
    def __init__(self):
        self.buffer = b""
        self.blocks = {}
        self.stop = False

    def feed(self, chunk):
        self.buffer += chunk
        if len(self.buffer) > 2_000_000:
            raise ValueError("Слишком большое событие API.")
        events = []
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if raw == b"[DONE]":
                continue
            value = json.loads(raw)
            kind, index = value.get("type"), value.get("index")
            if kind == "content_block_start":
                block = dict(value["content_block"])
                self.blocks[index] = block
                if block.get("type") == "text" and block.get("text"):
                    events.append(block["text"])
            elif kind == "content_block_delta":
                block = self.blocks[index]
                delta = value["delta"]
                if delta.get("type") == "text_delta":
                    text = delta.get("text", "")
                    block["text"] = block.get("text", "") + text
                    events.append(text)
                elif delta.get("type") == "input_json_delta":
                    block["_partial"] = block.get("_partial", "") + delta["partial_json"]
            elif kind == "content_block_stop":
                block = self.blocks[index]
                if "_partial" in block:
                    block["input"] = json.loads(block.pop("_partial"))
            elif kind == "message_stop":
                self.stop = True
            elif kind == "error":
                raise ValueError("API сообщил об ошибке потока.")
        return events
