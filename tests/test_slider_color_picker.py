"""GUI regression checks for locking a picked color until the pointer re-enters."""

import tkinter as tk
import unittest
from tkinter import ttk
from unittest.mock import patch

from app_volume_manager.settings import SettingsError
from tests.support import FakePreferenceStore, descendants, open_window


def click_button(dialog, text):
    next(
        child for child in descendants(dialog)
        if isinstance(child, ttk.Button) and child.cget("text") == text
    ).invoke()


class SliderColorPickerInteractionTests(unittest.TestCase):
    def use_dialog(self, app, steps):
        """Open the modal color dialog and run `steps(dialog)` while it is up."""
        errors = []

        def run():
            dialog = next(child for child in app.root.winfo_children() if isinstance(child, tk.Toplevel))
            try:
                steps(dialog)
            except BaseException as exc:
                errors.append(exc)
                dialog.destroy()

        app.root.after(150, run)
        app.edit_slider_thumb_color()
        if errors:
            raise errors[0]

    def test_palette_and_hue_clicks_stay_fixed_until_pointer_leaves(self):
        app = open_window(self)

        def steps(dialog):
            canvases = [child for child in descendants(dialog) if isinstance(child, tk.Canvas)]
            palette = next(canvas for canvas in canvases if int(canvas.cget("width")) == 230)
            hue = next(canvas for canvas in canvases if int(canvas.cget("width")) == 18)
            # Tk drops generated pointer events for widgets that aren't mapped yet.
            while not (palette.winfo_ismapped() and hue.winfo_ismapped()):
                app.root.update()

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
            click_button(dialog, "Cancel")

        self.use_dialog(app, steps)

    def test_reset_to_default_previews_and_saves_blue(self):
        app = open_window(self, preference_store=FakePreferenceStore(color="#AB12CD"))

        def steps(dialog):
            click_button(dialog, "Reset to default")
            self.assertEqual(app.slider_thumb_color, "#1677FF")
            click_button(dialog, "Save color")
            self.assertIn("saved", app.status_var.get().casefold())

        self.use_dialog(app, steps)
        self.assertEqual(app.preference_store.saved_colors, ["#1677FF"])

    def test_failed_save_shows_the_save_error_and_keeps_the_dialog_open(self):
        store = FakePreferenceStore()
        store.error = SettingsError("Could not save settings to preferences.json: read only")
        app = open_window(self, preference_store=store)

        def steps(dialog):
            with patch("app_volume_manager.ui.slider_color_dialog.messagebox.showerror") as error:
                click_button(dialog, "Save color")
            self.assertEqual(error.call_args.args[1], str(store.error))
            self.assertTrue(dialog.winfo_exists())
            click_button(dialog, "Cancel")

        self.use_dialog(app, steps)


if __name__ == "__main__":
    unittest.main()
