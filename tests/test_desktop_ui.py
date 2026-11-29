import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop_core as core
import lab

try:
    from PySide6.QtWidgets import QApplication
    from desktop import MainWindow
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

    def test_window_sessions_and_configuration(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "data_dir", return_value=Path(temp) / "data"):
            root = Path(temp) / "projects"
            project = root / "demo"
            lab.init(project)
            core.save_settings(dict(core.DEFAULT_SETTINGS, projects=str(root), check_updates=False))
            window = MainWindow()
            window.show()
            self.application.processEvents()
            self.assertEqual(window.project, project)
            self.assertTrue(window.session)
            window.new_session()
            self.assertEqual(len(core.sessions(project)), 2)
            window.configuration.fields["candle_x"].setValue(42)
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


if __name__ == "__main__":
    unittest.main()
