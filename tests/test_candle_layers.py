import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import candle_layers
import lab


class CandleLayersTests(unittest.TestCase):
    def test_alignment_requires_same_dimensions_and_timing(self):
        stream = {"width": 96, "height": 96, "avg_frame_rate": "24/1"}
        source = {"stream": stream, "duration": 4}
        for matte in ({"stream": dict(stream, height=94), "duration": 4},
                      {"stream": dict(stream, avg_frame_rate="25/1"), "duration": 4},
                      {"stream": stream, "duration": 3}):
            with self.subTest(matte=matte), self.assertRaises(ValueError):
                candle_layers.validate({"candle": source, "candle_body": matte})

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg unavailable")
    def test_matte_stabilizes_dark_body_without_delaying_flame(self):
        with tempfile.TemporaryDirectory() as path:
            work = Path(path)
            source = []
            for index in range(5):
                flame_x = 20 if index < 2 else 60
                plate = Image.new("RGB", (96, 96), (0, 0, 0))
                draw = ImageDraw.Draw(plate)
                draw.rectangle((flame_x, 10, flame_x+9, 23), fill=(240, 110, 30))
                draw.rectangle((73, 33, 85, 43), fill=(80, 60, 30))
                body = Image.new("L", plate.size)
                draw = ImageDraw.Draw(body)
                draw.rectangle((30, 45, 54, 82), fill=255)
                if index == 2:
                    draw.rectangle((36, 55, 48, 73), fill=0)
                flame = Image.new("L", plate.size)
                ImageDraw.Draw(flame).rectangle((flame_x, 10, flame_x+9, 23), fill=255)
                glow = Image.new("L", plate.size)
                ImageDraw.Draw(glow).rectangle((73, 33, 85, 43), fill=128)
                for prefix, image in (("plate", plate), ("body", body), ("flame", flame), ("glow", glow)):
                    image.save(work / f"{prefix}{index}.png")
            for prefix in ("plate", "body", "flame", "glow"):
                source.extend(("-framerate", 24, "-start_number", 0, "-i", work / f"{prefix}%d.png"))
            graph = "[0:v]format=gbrp[base];" + candle_layers.graph(
                "1:v", {"candle_body": "2:v", "candle_flame": "3:v", "candle_glow": "4:v"},
                (96, 96), (96, 96, 0, 0), 24, 1, 0, "base")
            lab.ff(["-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x346ab0:s=96x96:r=24",
                    *source, "-filter_complex", graph + "[out]", "-map", "[out]", "-frames:v", "5",
                    "-threads", "1", work / "frame%d.png"], True)
            with Image.open(work / "frame3.png") as frame:
                self.assertLess(max(frame.getpixel((42, 64))[:3]), 19)
                self.assertGreater(frame.getpixel((64, 16))[0], 200)
                self.assertLess(frame.getpixel((24, 16))[0], 90)
                self.assertGreater(frame.getpixel((78, 38))[0], frame.getpixel((70, 38))[0] + 15)
