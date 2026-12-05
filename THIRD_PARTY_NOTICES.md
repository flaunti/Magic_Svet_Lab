# Third-party software notices

Magic Svet Lab uses separately replaceable runtime libraries and programs.

- CPython 3.10.11 — Python Software Foundation License, source and license: https://www.python.org/downloads/release/python-31011/
- Qt 6.8.3 and Qt for Python / PySide6 Essentials and Shiboken 6.8.3 — LGPL-3.0-only. Unmodified dynamically linked runtime libraries from the official Python wheels. Source: https://download.qt.io/archive/qt/6.8/6.8.3/single/qt-everywhere-src-6.8.3.tar.xz and https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.8.3-src/pyside-setup-everywhere-src-6.8.3.tar.xz. Additional Qt license notices: https://doc.qt.io/qt-6/licenses-used-in-qt.html and https://doc.qt.io/qtforpython-6/licenses.html. The LGPL and GPL texts are included in the release runtime. Users may replace or modify these libraries and reverse engineer the application as needed to debug such modifications; no technical restriction prevents replacing the DLLs and Qt extensions in the runtime directory.
- Cryptography 46.0.5 — Apache-2.0 OR BSD-3-Clause; source: https://github.com/pyca/cryptography/tree/46.0.5. Its wheel includes OpenSSL; see the corresponding notices and source at https://openssl.org/.
- CFFI 2.0.0 — MIT; source: https://github.com/python-cffi/cffi/tree/v2.0.0.
- PyInstaller 6.16.0 — GPL with bootloader exception; source and exception: https://github.com/pyinstaller/pyinstaller/tree/v6.16.0.
- Inno Setup 6.7.4 — installer technology by Jordan Russell and Martijn Laan; source and license: https://github.com/jrsoftware/issrc/tree/is-6_7_4.
- FFmpeg 9.0.2 Windows Essentials build by Gyan Doshi — GPLv3. For the public installer it is downloaded separately, directly from the upstream publisher during installation, with a pinned SHA-256, into the private application runtime directory. It is not included in the GitHub release installer. Upstream binaries and license: https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2. FFmpeg sources: https://github.com/FFmpeg/FFmpeg/commit/946fcce07b. FFmpeg is invoked as an independent command-line program, not linked into Magic Svet Lab.

The included license files retain their original copyright and license text. These third-party projects are not authored by Magic Svet.

The Wildberries workflow uses Pillow under the MIT-CMU License and Noto Sans Runic under SIL OFL 1.1. See the [Pillow project](https://github.com/python-pillow/Pillow), [the bundled font license](assets/noto-runic/OFL.txt) and [the font source](https://github.com/google/fonts/tree/8b0a1d0f5983c89bc2b93f1b5fb55f9e252744b5/ofl/notosansrunic).

Automatic mattes use [OpenCV](https://github.com/opencv/opencv) and the [U²-NetP model](https://github.com/xuebinqin/U-2-Net), both Apache-2.0. The ONNX model is the unmodified artifact [distributed by rembg](https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx) with SHA-256 `309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8`. The [model license](assets/u2netp/LICENSE.txt) is included in the repository and app. The pulse workflow uses [Librosa](https://github.com/librosa/librosa) under the ISC license. The distributions' dependency notices are included in the runtime.
