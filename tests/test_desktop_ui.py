import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import desktop_core as core
import lab

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
    from desktop import MainWindow, SettingsDialog, STYLE, app_icon, install_russian_translation, scaled_style
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class DesktopUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.application = QApplication.instance() or QApplication([])
        cls.application.setStyleSheet(STYLE)
        install_russian_translation(cls.application)

    def test_application_icon(self):
        icon = app_icon()
        self.assertFalse(icon.isNull())
        self.assertEqual({(size.width(), size.height()) for size in icon.availableSizes()},
                         {(s, s) for s in (16, 24, 32, 48, 64, 128, 256)})
        self.assertLess(icon.pixmap(32, 32).toImage().pixelColor(0, 0).alpha(), 255)

    def test_window_sessions_and_configuration(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "data_dir", return_value=Path(temp) / "data"):
            root = Path(temp) / "projects"
            project = root / "demo"
            lab.init(project)
            core.save_settings(dict(core.DEFAULT_SETTINGS, projects=str(root), check_updates=False))
            window = MainWindow()
            self.assertFalse(window.windowIcon().isNull())
            window.show()
            self.application.processEvents()
            self.assertEqual(window.project, project)
            self.assertTrue(window.session)
            window.new_session()
            self.assertEqual(len(core.sessions(project)), 2)
            window.configuration.fields["candle_x"].setValue(42)
            self.assertNotIn("rune", window.configuration.fields)
            self.assertNotIn("botanicals", window.configuration.fields)
            self.assertNotIn("wb_article", window.configuration.fields)
            window.save_config()
            self.assertEqual(core.config(project)["candle_x"], 0.42)
            with patch.object(core, "load_key", return_value="test-key"), patch.object(
                    window.chat, "_send", return_value=None):
                window.composer.setPlainText("Тест без сети")
                window.send_chat()
                window.on_chat_text("**Ответ**")
                window.on_chat_done("")
                self.assertIn("Ответ", window.transcript.toPlainText())
                self.assertEqual(core.sessions(project)[-1]["messages"][-1]["text"], "**Ответ**")
            window.close()

    def test_demo_guidance_and_model_chooser(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "data_dir", return_value=Path(temp) / "data"):
            root = Path(temp) / "projects"
            project = root / "demo"
            lab.init(project)
            cfg = core.config(project) | dict(duration=18, outro=3, width=640, height=360, fps=24,
                                             phase_cuts=[5, 10], transition=1, encoder="libx264",
                                             rune="existing metadata")
            core.save_config(project, cfg)
            for name in ("candle.mp4", "bg_1.mp4", "bg_2.mp4", "bg_3.mp4", "music_1.wav",
                         "music_2.wav", "music_3.wav", "logo_herb.png"):
                (project / "input" / name).write_bytes(b"test")
            core.save_settings(dict(core.DEFAULT_SETTINGS, projects=str(root), check_updates=False))
            window = MainWindow()
            self.assertIn("Тестовый выпуск", window.workflow_title.text())
            self.assertEqual(window.workflow_button.text(), "Анализировать")
            self.assertEqual(window.table.rowCount(), 8)
            self.assertFalse(window.import_button.isEnabled())
            with patch.object(window, "analyze") as analyze:
                window.workflow_next()
                analyze.assert_called_once()
            window.fill_example()
            self.assertIn("18-секундный", window.composer.toPlainText())
            self.assertFalse(window.session["messages"])
            window.configuration.fields["candle_x"].setValue(45)
            window.save_config()
            self.assertEqual(core.config(project)["rune"], "existing metadata")
            core.atomic_json(project / "output" / "analysis.json", {})
            window.refresh_controls()
            self.assertEqual(window.workflow_button.text(), "Создать три кадра")
            self.assertTrue(window.preview_button.isEnabled())
            self.assertFalse(window.render_button.isEnabled())
            with patch.object(window, "preview") as preview:
                window.workflow_next()
                preview.assert_called_once()
            dialog = SettingsDialog(window.settings, window)
            dialog.show()
            self.application.processEvents()
            self.assertGreater(dialog.model.count(), 1)
            self.assertEqual(dialog.model.currentData(), core.DEFAULT_SETTINGS["model"])
            self.assertIn("Claude Haiku", dialog.model.currentText())
            self.assertTrue(dialog.auto.grab().toImage().width() > 0)
            dialog.set_models(["anthropic/claude-sonnet-4-6"], "anthropic/claude-sonnet-4-6")
            self.assertIn("Claude Sonnet 4.6", dialog.model.currentText())
            fake_reply = Mock()
            fake_reply.attribute.return_value = 200
            fake_reply.error.return_value = QNetworkReply.NetworkError.NoError
            fake_reply.readAll.return_value = json.dumps({"data": [
                {"id": "anthropic/claude-haiku-4-5"}, {"id": "anthropic/claude-sonnet-4-6"}, {"id": "openai/gpt-test"}]}).encode()
            with patch.object(core, "load_key", return_value="test-key"), patch.object(
                    dialog.catalog, "get", return_value=fake_reply) as get:
                dialog.fetch_models()
                request = get.call_args.args[0]
                self.assertEqual(request.url().toString(), "https://api.proxyapi.ru/v1/models")
                self.assertEqual(bytes(request.rawHeader("Authorization")), b"Bearer test-key")
                self.assertEqual(request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute),
                                 QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
                dialog.catalog_finished(fake_reply, core.DEFAULT_SETTINGS["endpoint"])
                self.assertEqual(dialog.model.count(), 2)
                self.assertEqual(dialog.model.currentData(), "anthropic/claude-sonnet-4-6")
            dialog.close()
            window.close()

    def test_update_offer_and_launch_are_blocked_during_operation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "data_dir", return_value=Path(temp) / "data"):
            core.save_settings(dict(core.DEFAULT_SETTINGS, projects=str(Path(temp) / "projects"), check_updates=False))
            window = MainWindow()
            window.pending_update = {"tag": "v0.4.1"}
            window.worker = object()
            with patch.object(window, "handle_update") as offer, patch.object(window, "warning"), patch(
                    "desktop.subprocess.Popen") as launch:
                window.offer_pending()
                window.install_update("fake")
                offer.assert_not_called()
                launch.assert_not_called()
                window.worker = None
                window.offer_pending()
                offer.assert_called_once_with({"tag": "v0.4.1"})
            window.close()

    def test_scale_preferences_window_state_and_dark_table(self):
        self.assertEqual(core.effective_ui_scale(0, 2560, 1440), 125)
        self.assertEqual(core.effective_ui_scale(0, 1920, 1080), 115)
        self.assertEqual(core.effective_ui_scale(150, 1280, 720), 150)
        self.assertIn("font-size:22px", scaled_style(150))
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "data_dir", return_value=Path(temp) / "data"):
            core.save_settings(dict(core.DEFAULT_SETTINGS, projects=str(Path(temp) / "projects"), check_updates=False))
            window = MainWindow()
            self.assertTrue(window.isMaximized())
            self.assertTrue(window.table.verticalHeader().isHidden())
            self.assertFalse(window.table.isCornerButtonEnabled())
            window.set_scale(150)
            self.assertEqual(window.interface_scale, 150)
            self.assertEqual(core.settings()["ui_scale"], 150)
            self.assertEqual(window.transcript.document().defaultFont().pixelSize(), 22)
            settings = SettingsDialog(window.settings, window)
            self.assertEqual(settings.scale.currentData(), 150)
            settings.close()
            window.showNormal()
            self.application.processEvents()
            window.close()
            self.assertTrue((core.data_dir() / "window.json").is_file())
            reopened = MainWindow()
            self.assertEqual(reopened.interface_scale, 150)
            self.assertFalse(reopened.isMaximized())
            reopened.close()


if __name__ == "__main__":
    unittest.main()
