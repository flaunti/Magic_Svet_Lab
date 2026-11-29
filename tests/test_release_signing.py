import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization

import desktop_core as core
import desktop_updates as updates
import sign_release


class ReleaseSigningTests(unittest.TestCase):
    def test_windows_key_and_signing_without_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            key_dir = root / "keys"

            def fake_dpapi(value, decrypt=False):
                return value[7:] if decrypt else b"DPAPI!!" + value

            with patch.object(sign_release.gateway, "dpapi", side_effect=fake_dpapi):
                sign_release.generate_key(key_dir, windows=True)
                private = key_dir / "release_private_key.dpapi"
                public = serialization.load_pem_public_key((key_dir / "release_public_key.pem").read_bytes())
                original = private.read_bytes()
                with self.assertRaises(FileExistsError):
                    sign_release.generate_key(key_dir, windows=True)
                self.assertEqual(private.read_bytes(), original)
                installer = root / updates.installer_name("v0.4.0")
                installer.write_bytes(b"installer fixture only")
                with patch.object(sys, "argv", ["sign_release.py", "sign", str(private), "v0.4.0", str(installer)]):
                    sign_release.main()
                manifest = updates.verify_manifest((root / updates.MANIFEST).read_bytes(),
                                                   (root / updates.SIGNATURE).read_bytes(), "v0.4.0", public)
                updates.verify_file(installer, manifest)
                installer.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    updates.verify_file(installer, manifest)

    def test_runtime_discovers_installer_downloaded_ffmpeg(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "runtime_path", return_value=Path(temp)):
            direct = Path(temp) / "ffmpeg"
            installed = direct / core.FFMPEG_DISTRIBUTION / "bin"
            installed.mkdir(parents=True)
            (installed / "ffmpeg.exe").touch()
            self.assertIsNone(core.bundled_ffmpeg_directory())
            (installed / "ffprobe.exe").touch()
            self.assertEqual(core.bundled_ffmpeg_directory(), installed)
            (direct / "ffmpeg.exe").touch()
            (direct / "ffprobe.exe").touch()
            self.assertEqual(core.bundled_ffmpeg_directory(), direct)


if __name__ == "__main__":
    unittest.main()
