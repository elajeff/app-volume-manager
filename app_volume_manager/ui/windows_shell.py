"""Win32 calls for the taskbar identity and display scaling."""

import ctypes

APP_USER_MODEL_ID = "AppVolumeManager.Desktop"


def enable_display_scaling() -> None:
    """Let Tk draw at the display's scale instead of Windows stretching a 100% window.

    Must run before the first window is created.
    """
    ctypes.windll.user32.SetProcessDPIAware()


def set_app_user_model_id() -> None:
    """Give the source-run app its own Windows taskbar identity instead of Python's."""
    try:
        setter = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        setter.argtypes = [ctypes.c_wchar_p]
        setter.restype = ctypes.c_long
        setter(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        # The explicit window icon still provides a fallback.
        pass
