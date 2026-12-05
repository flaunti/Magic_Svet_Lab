# -*- mode: python ; coding: utf-8 -*-
import os
import sys
import importlib.metadata as metadata
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_delvewheel_libs_directory

root = Path(SPECPATH)
key = os.environ.get("MAGIC_UPDATE_PUBLIC_KEY")
icon = str(root / "assets" / "magic_svet_lab.ico")
datas = [(str(root / "THIRD_PARTY_NOTICES.md"), "licenses"), (icon, "assets"),
         (str(root / "assets" / "noto-runic"), "assets/noto-runic"),
         (str(root / "assets" / "u2netp"), "assets/u2netp"),
         (str(root / "WB_CARDS.md"), "docs")]
datas += collect_data_files("librosa", includes=["**/*.pyi", "**/*.txt"])
binaries = []
datas, binaries = collect_delvewheel_libs_directory("soxr", datas=datas, binaries=binaries)
if os.environ.get("MAGIC_FFMPEG_MODE") != "online":
    ffmpeg = Path(os.environ["MAGIC_FFMPEG_DIR"])
    datas.extend([(str(ffmpeg / "LICENSE"), "ffmpeg"),
                  (str(Path(os.environ["MAGIC_FFMPEG_NOTICE"])), "ffmpeg")])
    binaries.extend((str(ffmpeg / "bin" / name), "ffmpeg") for name in ("ffmpeg.exe", "ffprobe.exe"))
license_dir = os.environ.get("MAGIC_LICENSE_DIR")
if license_dir:
    datas.extend((str(path), "licenses") for path in Path(license_dir).glob("*.txt"))
python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.is_file():
    datas.append((str(python_license), "licenses/Python"))
for package in ("PySide6-Essentials", "shiboken6", "cryptography", "cffi", "pyinstaller", "Pillow",
                "opencv-python", "numpy", "librosa", "scipy", "numba", "llvmlite", "scikit-learn",
                "lazy-loader", "soundfile", "soxr", "pooch", "audioread", "joblib", "msgpack", "decorator",
                "threadpoolctl", "typing-extensions", "requests", "urllib3", "certifi", "idna",
                "charset-normalizer", "platformdirs", "packaging"):
    distribution = metadata.distribution(package)
    for path in distribution.files or []:
        if path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "AUTHORS")):
            source = distribution.locate_file(path)
            if source.is_file():
                datas.append((str(source), "licenses/" + package))
if key:
    datas.append((key, "."))
a = Analysis([str(root / "desktop.py")], pathex=[str(root)], binaries=binaries, datas=datas,
             hiddenimports=["desktop_worker", "desktop_updates", "PySide6.QtNetwork"],
             excludes=["tkinter", "PyQt5", "PyQt6", "rembg", "onnxruntime", "onnx", "matplotlib",
                       "pandas", "IPython", "pytest", "tensorflow", "keras", "tf_keras", "tensorboard",
                       "torch", "torchaudio", "torchvision", "jax", "jaxlib"],
             module_collection_mode={"librosa": "pyz+py", "numba": "pyz+py"}, noarchive=False)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MagicSvetLab",
          debug=False, strip=False, upx=False, console=False, icon=icon)
worker = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MagicSvetLabWorker",
             debug=False, strip=False, upx=False, console=True, icon=icon)
coll = COLLECT(gui, worker, a.binaries, a.datas, strip=False, upx=False, name="MagicSvetLab")
