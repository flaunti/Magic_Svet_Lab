# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

root = Path(SPECPATH)
ffmpeg = Path(os.environ["MAGIC_FFMPEG_DIR"])
key = os.environ.get("MAGIC_UPDATE_PUBLIC_KEY")
datas = [(str(ffmpeg / "LICENSE"), "ffmpeg"),
         (str(Path(os.environ["MAGIC_FFMPEG_NOTICE"])), "ffmpeg")]
if key:
    datas.append((key, "."))
binaries = [(str(ffmpeg / "bin" / name), "ffmpeg") for name in ("ffmpeg.exe", "ffprobe.exe")]
a = Analysis([str(root / "desktop.py")], pathex=[str(root)], binaries=binaries, datas=datas,
             hiddenimports=["desktop_worker", "desktop_updates", "PySide6.QtNetwork"],
             excludes=["tkinter", "PyQt5", "PyQt6"], noarchive=False)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MagicSvetLab",
          debug=False, strip=False, upx=False, console=False)
worker = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MagicSvetLabWorker",
             debug=False, strip=False, upx=False, console=True)
coll = COLLECT(gui, worker, a.binaries, a.datas, strip=False, upx=False, name="MagicSvetLab")
