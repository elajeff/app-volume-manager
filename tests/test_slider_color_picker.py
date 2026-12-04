"""GUI regression checks for locking a picked color until the pointer re-enters."""

import tkinter as tk
import unittest
from tkinter import ttk
from unittest.mock import patch

from app_volume_manager.settings import SettingsError
from tests.support import FakePreferenceStore, descendants, open_window


class SliderColorPickerInteractionTests(unittest.TestCase):
    def test_palette_and_hue_clicks_stay_fixed_until_pointer_leaves(self):
        app = open_window(self)
        root = app.root
        callback_errors = []

        def exercise_picker():
            try:
                dialogs = [child for child in root.winfo_children() if isinstance(child, tk.Toplevel)]
                self.assertEqual(len(dialogs), 1)
                dialog = dialogs[0]
                canvases = [child for child in descendants(dialog) if isinstance(child, tk.Canvas)]
                palette = next(canvas for canvas in canvases if int(canvas.cget("width")) == 230)
                hue = next(canvas for canvas in canvases if int(canvas.cget("width")) == 18)
                # Tk drops generated pointer events for widgets that aren't mapped yet.
                while not (palette.winfo_ismapped() and hue.winfo_ismapped()):
                    root.update()

                # Click the palette, then move within it toward the edge as a user
                # might while heading for Save. The clicked color must stay fixed.
                palette.event_generate("<Motion>", x=90, y=70, when="now")
                palette.event_generate("<Button-1>", x=90, y=70, when="now")
                selected_palette_color = app.slider_thumb_color
                palette.event_generate("<Motion>", x=220, y=0, when="now")
                self.assertEqual(app.slider_thumb_color, selected_palette_color)
                palette.event_generate("<Leave>", when="now")
                palette.event_generate("<Motion>", x=220, y=0, when="now")
                self.assertNotEqual(app.slider_thumb_color, selected_palette_color)

                # The hue marker/color similarly stays fixed after a click, then
                # hover selection works again after the pointer leaves and returns.
                hue.event_generate("<Motion>", x=8, y=35, when="now")
                hue.event_generate("<Button-1>", x=8, y=50, when="now")
                selected_hue_color = app.slider_thumb_color
                hue.event_generate("<Motion>", x=8, y=130, when="now")
                self.assertEqual(app.slider_thumb_color, selected_hue_color)
                hue.event_generate("<Leave>", when="now")
                hue.event_generate("<Motion>", x=8, y=130, when="now")
                self.assertNotEqual(app.slider_thumb_color, selected_hue_color)

                cancel_button = next(
                    child for child in descendants(dialog)
                    if isinstance(child, ttk.Button) and child.cget("text") == "Cancel"
                )
                cancel_button.invoke()
            except BaseException as exc:
                callback_errors.append(exc)
                for child in root.winfo_children():
                    if isinstance(child, tk.Toplevel):
                        child.destroy()

        root.after(150, exercise_picker)
        app.edit_slider_thumb_color()
        if callback_errors:
            raise callback_errors[0]

    def test_reset_to_default_previews_and_saves_blue(self):
        app = open_window(self, preference_store=FakePreferenceStore(color="#AB12CD"))
        root = app.root
        saved_colors = app.preference_store.saved_colors
        callback_errors = []

        def reset_and_save():
            try:
                dialog = next(
                    child for child in root.winfo_children()
                    if isinstance(child, tk.Toplevel)
                )
                buttons = [
                    child for child in descendants(dialog)
                    if isinstance(child, ttk.Button)
                ]
                reset_button = next(button for button in buttons if button.cget("text") == "Reset to default")
                reset_button.invoke()
                self.assertEqual(app.slider_thumb_color, "#1677FF")
                save_button = next(button for button in buttons if button.cget("text") == "Save color")
                save_button.invoke()
                # The 300 ms session poll can overwrite the status once control returns to the loop.
                self.assertIn("saved", app.status_var.get().casefold())
            except BaseException as exc:
                callback_errors.append(exc)
                for child in root.winfo_children():
                    if isinstance(child, tk.Toplevel):
                        child.destroy()

        root.after(150, reset_and_save)
        app.edit_slider_thumb_color()
        if callback_errors:
            raise callback_errors[0]
        self.assertEqual(saved_colors, ["#1677FF"])

    def test_failed_save_shows_the_save_error_and_keeps_the_dialog_open(self):
        store = FakePreferenceStore()
        store.error = SettingsError("Could not save settings to preferences.json: read only")
        app = open_window(self, preference_store=store)
        root = app.root
        callback_errors = []
        shown = []

        def save_and_cancel():
            try:
                dialog = next(
                    child for child in root.winfo_children()
                    if isinstance(child, tk.Toplevel)
                )
                buttons = [
                    child for child in descendants(dialog)
                    if isinstance(child, ttk.Button)
                ]
                with patch(
                    "app_volume_manager.ui.slider_color_dialog.messagebox.showerror",
                    side_effect=lambda *args, **kwargs: shown.append(args[1]),
                ):
                    next(button for button in buttons if button.cget("text") == "Save color").invoke()
                self.assertTrue(dialog.winfo_exists())
                next(button for button in buttons if button.cget("text") == "Cancel").invoke()
            except BaseException as exc:
                callback_errors.append(exc)
                for child in root.winfo_children():
                    if isinstance(child, tk.Toplevel):
                        child.destroy()

        root.after(150, save_and_cancel)
        app.edit_slider_thumb_color()
        if callback_errors:
            raise callback_errors[0]
        self.assertEqual(shown, [str(store.error)])


if __name__ == "__main__":
    unittest.main()
