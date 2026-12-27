import unittest
from types import SimpleNamespace

from app_volume_manager.color_utils import hex_to_rgb, normalize_hex_color, rgb_to_hex
from app_volume_manager.ui.slider_color_dialog import SliderColorDialog
from tests.support import FakePreferenceStore, open_window


class SliderColorHelperTests(unittest.TestCase):
    def test_normalization_and_hex_rgb_round_trip(self):
        self.assertEqual(normalize_hex_color(" aB12cD "), "#AB12CD")
        self.assertEqual(hex_to_rgb("#1677FF"), (22, 119, 255))
        self.assertEqual(rgb_to_hex(22, 119, 255), "#1677FF")

    def test_invalid_hex_colors_and_rgb_channels_are_rejected(self):
        for value in ("blue", "#123", "#GGGGGG", "#12345678"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_hex_color(value)
        for channels in ((-1, 0, 0), (0, 256, 0), (1.5, 2, 3)):
            with self.subTest(channels=channels), self.assertRaises(ValueError):
                rgb_to_hex(*channels)


class HueMarkerTests(unittest.TestCase):
    def test_marker_stays_at_the_bottom_of_the_strip(self):
        app = open_window(self)
        dialog = SliderColorDialog(app.root, "#1677FF", FakePreferenceStore(), lambda _color: None, lambda _text: None)
        bottom = dialog.palette_height - 1
        dialog.set_hue_point(SimpleNamespace(y=bottom))
        marker_lines = dialog.hue_canvas.find_withtag("hue-marker")
        self.assertIn(bottom, [dialog.hue_canvas.coords(line)[1] for line in marker_lines])


if __name__ == "__main__":
    unittest.main()
