import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app
from app_volume_manager.audio_monitor import AudioSessionMonitor
from tests.support import open_window


class LoggingTests(unittest.TestCase):
    def test_warnings_are_written_next_to_the_settings_file(self):
        root = logging.getLogger()
        saved_handlers, saved_level = root.handlers[:], root.level
        root.handlers.clear()

        def restore():
            root.handlers.clear()
            root.handlers.extend(saved_handlers)
            root.setLevel(saved_level)

        self.addCleanup(restore)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(app, "default_settings_path", return_value=Path(folder) / "sub" / "settings.json"):
                app.configure_logging()
            logging.getLogger("app_volume_manager.test").info("not recorded")
            try:
                raise RuntimeError("broken callback")
            except RuntimeError:
                logging.getLogger("app_volume_manager.test").exception("Something failed")
            for handler in root.handlers:
                handler.close()
            text = (Path(folder) / "sub" / "app.log").read_text(encoding="utf-8")
        self.assertIn("Something failed", text)
        self.assertIn("RuntimeError: broken callback", text)
        self.assertNotIn("not recorded", text)

    def test_a_button_error_is_logged(self):
        window = open_window(self)
        window.root.report_callback_exception = Mock()  # Keep the traceback out of the test output.
        app.log_callback_errors(window.root)
        with self.assertLogs("app", "ERROR") as logs:
            window.root.after(0, Mock(side_effect=RuntimeError("broken button")))
            window.root.update()
        self.assertIn("broken button", logs.output[0])

    def test_a_repeated_scan_problem_is_logged_once_until_it_clears(self):
        window = open_window(self)
        failing = Mock(side_effect=OSError("no audio service"))
        with self.assertLogs("app_volume_manager.ui.main_window", "WARNING") as logs:
            with patch.object(window.backend, "get_sessions", failing):
                window._scan_sessions()
                window._scan_sessions()
            self.assertEqual(len(logs.output), 1)
            window._scan_sessions()
            with patch.object(window.backend, "get_sessions", failing):
                window._scan_sessions()
        self.assertEqual(len(logs.output), 2)

    def test_a_repeated_monitor_error_is_logged_once(self):
        monitor = AudioSessionMonitor(lambda _kind: None)
        with self.assertLogs("app_volume_manager.audio_monitor", "WARNING") as logs:
            monitor._set_status(False, "device busy")
            monitor._set_status(True, "device busy")
        self.assertEqual(len(logs.output), 1)


if __name__ == "__main__":
    unittest.main()
