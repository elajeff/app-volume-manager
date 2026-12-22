"""Windows per-application volume manager."""

import argparse
import logging
import sys
import tkinter as tk
from logging.handlers import RotatingFileHandler

from app_volume_manager.settings import default_settings_path
from app_volume_manager.single_instance import SingleInstance
from app_volume_manager.ui import APP_NAME
from app_volume_manager.ui.main_window import VolumeManagerApp
from app_volume_manager.ui.windows_shell import enable_display_scaling, set_app_user_model_id

log = logging.getLogger(__name__)


def configure_logging() -> None:
    """Keep a small log of warnings and errors next to the settings file."""
    log_path = default_settings_path().with_name("app.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_path, maxBytes=200_000, backupCount=1, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])


def log_callback_errors(root: tk.Tk) -> None:
    """Log errors from buttons and timers. Tk only prints them, and pythonw has no console."""
    print_error = root.report_callback_exception

    def report(*error) -> None:
        log.error("Error in a window callback", exc_info=error)
        print_error(*error)

    root.report_callback_exception = report


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--minimized", action="store_true", help="Start hidden in the system tray")
    args = parser.parse_args()
    if sys.platform != "win32":
        print("App Volume Manager is a Windows-only application.", file=sys.stderr)
        return 1
    instance = SingleInstance()
    try:
        if not instance.acquire(show_existing=not args.minimized):
            return 0
        configure_logging()
        set_app_user_model_id()
        enable_display_scaling()
        root = tk.Tk()
        log_callback_errors(root)
        VolumeManagerApp(root, instance, start_minimized=args.minimized)
        root.mainloop()
        return 0
    except Exception:
        log.exception("The app stopped because of an error")
        raise
    finally:
        instance.close()


if __name__ == "__main__":
    raise SystemExit(main())
