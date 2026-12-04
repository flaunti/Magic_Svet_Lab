import base64
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import desktop_core as core
import desktop_updates as updates
import desktop_models as models
import gateway
import lab

VIDEO = {"streams": [{"codec_type": "video"}]}
AUDIO = {"streams": [{"codec_type": "audio"}]}


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "episode"
        lab.init(self.project)

    def test_project_never_overwrites(self):
        self.assertEqual(core.config(self.project)["candle_x"], 0.35)
        with self.assertRaises(FileExistsError):
            lab.init(self.project)
        for name in ("../other", "CON", "a:b", "a/b", "a\\b", "x."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                core.project_path(self.root, name)
        self.assertEqual(core.list_projects(self.root), [self.project])

    def test_import_and_conflict(self):
        source = self.root / "candle.mov"
        source.write_bytes(b"original")
        self.assertEqual(core.import_sources(self.project, [(source, VIDEO, "candle")]), 1)
        self.assertEqual(source.read_bytes(), b"original")
        target = self.project / "input" / "candle.mov"
        self.assertEqual(target.read_bytes(), b"original")
        with self.assertRaises(ValueError):
            core.import_sources(self.project, [(source, VIDEO, "candle")])
        with self.assertRaises(ValueError):
            core.import_sources(self.project, [(source, AUDIO, "bg_1")])
        self.assertEqual(target.read_bytes(), b"original")

    def test_short_project_uses_only_background_and_track(self):
        short = self.root / "short"
        lab.init(short, short=True)
        background, music = self.root / "фон.jpg", self.root / "песня.wav"
        background.write_bytes(b"background")
        music.write_bytes(b"music")
        self.assertEqual(core.suggest_slots([{"path": background, "info": VIDEO},
                                             {"path": music, "info": AUDIO}], "short"), ["bg_1", "music_1"])
        self.assertEqual(core.import_sources(short, [(background, VIDEO, "bg_1"), (music, AUDIO, "music_1")]), 2)
        _, config, files = lab.load(short)
        self.assertEqual(set(files), {"bg_1", "music_1"})
        self.assertEqual(lab.short_duration(config, {"music_1": {"duration": 5.13}}), 153 / 30)
        self.assertEqual(core.project_stage(short), "analyze")

    def test_suggestions_and_collection(self):
        path = self.root / "фон 2.mp4"
        path.write_bytes(b"fake")
        (self.root / "notes.txt").write_text("ignore")
        self.assertEqual(core.collect_paths([self.root, path]), [path])
        self.assertEqual(core.suggest_slots([{"path": path, "info": VIDEO}]), ["bg_2"])
        self.assertEqual(core.suggest_slots([{"path": path, "info": AUDIO}]), [""])

    def test_tool_proposal_is_read_only_and_restricted(self):
        before = (self.project / "project.json").read_bytes()
        self.assertEqual(core.proposed_config(self.project, {"candle_x": 0.4})["candle_x"], 0.4)
        for changes in ({"duration": 18}, {"candle_x": 4}, {"heartbeat_auto": "yes"}, {"candle_y": True},
                        {"rune": "test"}, {"botanicals": "test"}, {"wb_article": "test"}, {"protocol": "test"}):
            with self.assertRaises(ValueError):
                core.proposed_config(self.project, changes)
        self.assertEqual((self.project / "project.json").read_bytes(), before)

    def test_project_workflow_uses_existing_files_without_changing_them(self):
        self.assertEqual(core.project_stage(None), "welcome")
        self.assertEqual(core.project_stage(self.project), "sources")
        for name in ("candle.mp4", "bg_1.mp4", "bg_2.mp4", "bg_3.mp4", "music_1.wav",
                     "music_2.wav", "music_3.wav", "logo_herb.png"):
            (self.project / "input" / name).write_bytes(b"test")
        self.assertEqual(core.project_stage(self.project), "analyze")
        output = self.project / "output"
        output.mkdir()
        core.atomic_json(output / "analysis.json", {})
        self.assertEqual(core.project_stage(self.project), "preview")
        _, cfg, files = lab.load(self.project)
        for frame in ("start", "peak", "end"):
            (output / f"preview_{frame}.jpg").write_bytes(b"test")
        core.atomic_json(output / "preview.json", {"fingerprint": lab.fingerprint(cfg, files)})
        self.assertEqual(core.project_stage(self.project), "render")
        core.save_config(self.project, cfg | {"candle_x": 0.4})
        self.assertEqual(core.project_stage(self.project), "preview")
        (output / "final.mp4").write_bytes(b"test")
        self.assertEqual(core.project_stage(self.project), "result")
        core.atomic_json(output / "render_report.json", {"audio_target_pass": True})
        self.assertEqual(core.project_stage(self.project), "done")

    def test_sessions_separate_and_no_metadata_paths(self):
        with patch.object(core, "data_dir", return_value=self.root / "appdata"):
            core.save_sessions(self.project, [{"messages": ["test"]}])
            self.assertEqual(core.sessions(self.project), [{"messages": ["test"]}])
            self.assertEqual(core.sessions(self.root / "another"), [])
            self.assertNotEqual(core.history_path(self.project).parent, self.project)
        core.atomic_json(self.project / "output" / "analysis.json", {
            "candle": {"file": "private.mov", "duration": 3, "stream": {"width": 300, "tags": {"path": "secret"}}}})
        self.assertEqual(core.metadata_summary(self.project), {"candle": {"duration": 3, "width": 300}})

    def test_export_requires_qc_no_overwrite(self):
        output = self.project / "output"
        output.mkdir()
        for name in core.EXPORT_FILES:
            (output / name).write_bytes(b"data")
        core.atomic_json(output / "render_report.json", {"audio_target_pass": False})
        with self.assertRaises(ValueError):
            core.export_results(self.project, self.root / "results")
        core.atomic_json(output / "render_report.json", {"audio_target_pass": True})
        target = core.export_results(self.project, self.root / "results")
        self.assertEqual((target / "final.mp4").read_bytes(), b"data")
        with self.assertRaises(FileExistsError):
            core.export_results(self.project, self.root / "results")

    def test_api_domain_key_isolation(self):
        with patch.object(core, "data_dir", return_value=self.root / "appdata"), patch.object(
                gateway, "key_path", return_value=self.root / "gateway.dpapi"):
            self.assertEqual(core.credential_path("https://api.proxyapi.ru/v1"), self.root / "gateway.dpapi")
            self.assertNotEqual(core.credential_path("https://api.example.com"), core.credential_path(gateway.BASE))
            for value in ("http://example.com", "https://u:p@example.com", "https://example.com/?key=x"):
                with self.assertRaises(ValueError):
                    core.endpoint(value)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("MAGIC_TEST_DPAPI") == "1",
                         "Requires a normal Windows user profile; set MAGIC_TEST_DPAPI=1")
    def test_dpapi_synthetic_key(self):
        with patch.object(core, "data_dir", return_value=self.root / "appdata"):
            core.save_key("https://example.com", "synthetic-test-key")
            self.assertEqual(core.load_key("https://example.com"), "synthetic-test-key")
            self.assertNotIn(b"synthetic-test-key", core.credential_path("https://example.com").read_bytes())


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.payload = b"test installer (not executable)"
        self.manifest = dict(repository=updates.REPO, version="v0.4.2", installer=updates.installer_name("v0.4.2"),
                             sha256=hashlib.sha256(self.payload).hexdigest(), size=len(self.payload))
        self.raw = json.dumps(self.manifest).encode()
        self.sig = base64.b64encode(self.key.sign(self.raw))

    def test_signed_manifest_and_tampered(self):
        self.assertEqual(updates.verify_manifest(self.raw, self.sig, "v0.4.2", self.key.public_key()), self.manifest)
        with self.assertRaises(InvalidSignature):
            updates.verify_manifest(self.raw + b" ", self.sig, "v0.4.2", self.key.public_key())
        with self.assertRaises(ValueError):
            updates.verify_manifest(self.raw, self.sig, "v0.4.3", self.key.public_key())
        with self.assertRaises(InvalidSignature):
            updates.verify_manifest(self.raw, self.sig, "v0.4.2", Ed25519PrivateKey.generate().public_key())

    def test_download_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "download"
            path.write_bytes(self.payload)
            updates.verify_file(path, self.manifest)
            path.write_bytes(b"x" * len(self.payload))
            with self.assertRaises(ValueError):
                updates.verify_file(path, self.manifest)

    def test_stable_only(self):
        self.assertGreater(updates.version("v0.10.0"), updates.version("0.4.0"))
        with self.assertRaises(ValueError):
            updates.version("v0.4.1-rc1")
        for release in ({"tag_name": "v0.4.1-rc1", "prerelease": True}, {"tag_name": "v0.3.0"},
                        {"tag_name": "v0.4.1", "draft": True}):
            with patch.object(updates, "read_url", return_value=json.dumps(release).encode()):
                self.assertIsNone(updates.check())

    def test_reject_external_url(self):
        for url in ("http://github.com/test", "https://example.com/test", "https://github.com@example.com/x"):
            with self.assertRaises(ValueError):
                updates.safe_https(url)

    def test_no_release_404_is_not_a_network_error(self):
        missing = urllib.error.HTTPError(updates.LATEST, 404, "Not Found", {}, None)
        public = json.dumps({"full_name": updates.REPO, "private": False}).encode()
        with patch.object(updates, "read_url", side_effect=[missing, public]) as read:
            self.assertIsNone(updates.check())
            self.assertEqual(read.call_count, 2)
        with patch.object(updates, "read_url", side_effect=[missing, missing]):
            with self.assertRaisesRegex(RuntimeError, "Репозиторий недоступен"):
                updates.check()
        with patch.object(updates, "read_url", side_effect=urllib.error.URLError("offline")):
            with self.assertRaisesRegex(RuntimeError, "Нет связи"):
                updates.check()

    def test_missing_trust_anchor_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "runtime_path", return_value=Path(temp)):
            with self.assertRaises(ValueError):
                updates.verify_manifest(self.raw, self.sig, "v0.4.2")

    def test_release_check_download_and_recheck(self):
        tag = self.manifest["version"]
        names = [updates.MANIFEST, updates.SIGNATURE, self.manifest["installer"]]
        urls = {name: f"https://github.com/{updates.REPO}/releases/download/{tag}/{name}" for name in names}
        release = {"tag_name": tag, "body": "changes", "assets": [
            {"name": name, "browser_download_url": url} for name, url in urls.items()]}
        data = {updates.LATEST: json.dumps(release).encode(), urls[updates.MANIFEST]: self.raw,
                urls[updates.SIGNATURE]: self.sig}
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "data_dir", return_value=Path(temp)), patch.object(
                core, "VERSION", "0.4.1"), patch.object(
                updates, "public_key", return_value=self.key.public_key()), patch.object(
                updates, "read_url", side_effect=lambda url, maximum: data[url]), patch.object(
                updates, "open_url", return_value=io.BytesIO(self.payload)):
            info = updates.check(current="0.4.1")
            self.assertEqual(info["notes"], "changes")
            path = updates.download(info)
            self.assertEqual(updates.verified_installer(info, path), path)
            path.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                updates.verified_installer(info, path)


class ModelCatalogTests(unittest.TestCase):
    def test_catalog_filters_to_claude_messages_models(self):
        data = {"data": [{"id": "openai/gpt-test"}, {"id": "anthropic/claude-sonnet-4-6"},
                         {"id": "anthropic/claude-sonnet-4-6"}, {"id": "claude-haiku-4-5"},
                         {"id": "https://untrusted.example"}, {"id": 3}, None]}
        self.assertCountEqual(models.catalog_ids(data), ["anthropic/claude-sonnet-4-6", "claude-haiku-4-5"])
        self.assertIn("Claude Sonnet 4.6", models.label("anthropic/claude-sonnet-4-6"))
        with self.assertRaises(ValueError):
            models.catalog_ids({"unexpected": []})


if __name__ == "__main__":
    unittest.main()
