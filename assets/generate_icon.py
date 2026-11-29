"""Regenerate Windows ICO from the approved editable SVG (PySide6 + Pillow)."""
import os
from io import BytesIO
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PIL import Image

SIZES = (16, 24, 32, 48, 64, 128, 256)


def main():
    folder = Path(__file__).resolve().parent
    app = QGuiApplication([])
    renderer = QSvgRenderer(str(folder / "magic_svet_lab.svg"))
    if not renderer.isValid():
        raise ValueError("Invalid icon SVG")
    images = []
    for size in SIZES:
        raster = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        raster.fill(Qt.GlobalColor.transparent)
        painter = QPainter(raster)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        if not raster.save(buf, "PNG"):
            raise OSError("Unable to rasterize SVG")
        images.append(Image.open(BytesIO(bytes(buf.data()))).convert("RGBA"))
    images[-1].save(folder / "magic_svet_lab.ico", sizes=[(s, s) for s in SIZES], append_images=images[:-1])


if __name__ == "__main__":
    main()
