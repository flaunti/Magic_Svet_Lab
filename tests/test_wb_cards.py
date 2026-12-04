import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

try:
    from PIL import Image, ImageDraw, ImageFont
except ModuleNotFoundError as exc:
    if exc.name != "PIL":
        raise
    Image = None
else:
    import wb_cards as wb


@unittest.skipIf(Image is None, "Optional Pillow dependency is missing")
class WildberriesCardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_mask_preserves_dark_color_and_partial_alpha(self):
        source = self.root / "candle.png"
        mask = self.root / "mask.png"
        Image.new("RGB", (3, 1), (12, 8, 4)).save(source)
        alpha = Image.new("L", (3, 1))
        alpha.putdata([0, 100, 255])
        alpha.save(mask)
        original = source.read_bytes()

        result = wb.candle_layer(SimpleNamespace(candle=source, mask=mask))

        self.assertEqual(result.getpixel((1, 0)), (12, 8, 4, 100))
        self.assertEqual(result.getpixel((2, 0)), (12, 8, 4, 255))
        self.assertEqual(source.read_bytes(), original)

    def test_runic_font_contains_formula(self):
        font = ImageFont.truetype(str(wb.RUNES_FONT), 36)
        missing = bytes(font.getmask("\U0010ffff"))
        for rune in "ᛋᛟᛒ":
            self.assertNotEqual(bytes(font.getmask(rune)), missing)
        wb.add_text(ImageDraw.Draw(Image.new("RGB", wb.SIZE)), "ᛋ ᛟ ᛒ", wb.RUNES_FONT, 200, 36, "#e4c38d")

    def test_preview_approval_checks_inputs_and_artifacts(self):
        project = SimpleNamespace(output=self.root, fingerprint=lambda: [wb.REVISION, ["fixture"]])
        for name in wb.PREVIEWS:
            (self.root / name).write_bytes(b"preview")
        hashes = [wb.sha256(self.root / name) for name in wb.PREVIEWS]
        wb.lab.write_json(self.root / "preview.json", [project.fingerprint(), hashes])
        with self.assertRaisesRegex(ValueError, "командой approve"):
            wb.render(project)

        wb.approve(project)
        with self.assertRaisesRegex(ValueError, "изменились"):
            wb.checked_stamp(SimpleNamespace(output=self.root, fingerprint=lambda: [wb.REVISION, ["modified"]]))
        (self.root / wb.PREVIEWS[0]).write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "изменились"):
            wb.checked_stamp(project)
