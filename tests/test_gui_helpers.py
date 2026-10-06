import unittest
from app_gui import format_time_str, get_ui_font_family, RESOLUTION_MODES, LANGUAGE_OPTIONS
from i18n import TRANSLATIONS

class TestGuiHelpers(unittest.TestCase):
    def test_format_time_str(self):
        """Verify time formatting for minutes, seconds, and hours."""
        self.assertEqual(format_time_str(0), "00:00")
        self.assertEqual(format_time_str(5), "00:05")
        self.assertEqual(format_time_str(65), "01:05")
        self.assertEqual(format_time_str(600), "10:00")
        self.assertEqual(format_time_str(3600), "1:00:00")
        self.assertEqual(format_time_str(3665), "1:01:05")
        self.assertEqual(format_time_str(7325), "2:02:05")
        self.assertEqual(format_time_str(-1), "00:00")
        self.assertEqual(format_time_str(None), "00:00")

    def test_get_ui_font_family(self):
        """Verify fallback font families for various locales."""
        for lang in ["zh_TW", "ja", "ko", "th", "en", "es", "fr"]:
            font = get_ui_font_family(lang)
            self.assertIsInstance(font, str)
            self.assertGreater(len(font), 0)

    def test_resolution_modes(self):
        """Verify resolution modes have name, mode key, and query string."""
        self.assertGreaterEqual(len(RESOLUTION_MODES), 3)
        for label, mode_key, query in RESOLUTION_MODES:
            self.assertTrue(label)
            self.assertTrue(mode_key)
            self.assertTrue(query.startswith("&"))

    def test_language_options(self):
        """All GUI language options must be valid keys in i18n.TRANSLATIONS."""
        for label, lang_code in LANGUAGE_OPTIONS:
            self.assertTrue(label)
            self.assertIn(
                lang_code,
                TRANSLATIONS,
                f"Language option '{lang_code}' not found in TRANSLATIONS"
            )

if __name__ == "__main__":
    unittest.main()
