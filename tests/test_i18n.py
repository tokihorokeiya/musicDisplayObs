import unittest
import re
from i18n import TRANSLATIONS, get_text, get_theme_info

class TestI18n(unittest.TestCase):
    EXPECTED_LANGUAGES = [
        "zh_TW", "en", "ja", "ko", "es", "fr", "de",
        "pt", "it", "ru", "id", "vi", "th", "pl"
    ]

    def test_supported_languages_presence(self):
        """All 14 intended global languages must be present."""
        for lang in self.EXPECTED_LANGUAGES:
            self.assertIn(lang, TRANSLATIONS, f"Language '{lang}' is missing from TRANSLATIONS")
        # Ensure Simplified Chinese is strictly excluded per project requirements
        self.assertNotIn("zh_CN", TRANSLATIONS, "Simplified Chinese (zh_CN) must not be included")
        self.assertNotIn("zh", TRANSLATIONS, "Generic 'zh' must not be included (only zh_TW)")

    def test_key_parity_across_languages(self):
        """Every language must contain all keys present in the English translation."""
        en_keys = set(TRANSLATIONS["en"].keys())
        for lang in self.EXPECTED_LANGUAGES:
            lang_keys = set(TRANSLATIONS[lang].keys())
            missing_keys = en_keys - lang_keys
            self.assertEqual(
                missing_keys,
                set(),
                f"Language '{lang}' is missing keys: {missing_keys}"
            )

    def test_theme_descriptions_completeness(self):
        """All 135 themes must have a valid (name, description) tuple via get_theme_info in every language."""
        en_themes = set(TRANSLATIONS["en"]["themes"].keys())
        self.assertEqual(len(en_themes), 135, "English must have all 135 themes")
        self.assertEqual(
            set(TRANSLATIONS["zh_TW"]["themes"].keys()),
            en_themes,
            "zh_TW must have all 135 themes"
        )

        for lang in self.EXPECTED_LANGUAGES:
            themes = TRANSLATIONS[lang].get("themes", {})
            self.assertGreaterEqual(len(themes), 23, f"Language '{lang}' must have at least the 23 core themes")
            for theme_id in en_themes:
                info = get_theme_info(lang, theme_id)
                self.assertIsInstance(info, tuple, f"{lang} theme {theme_id} must be a tuple")
                self.assertEqual(len(info), 2, f"{lang} theme {theme_id} must have (name, desc)")
                name, desc = info
                self.assertTrue(name and isinstance(name, str), f"{lang} theme {theme_id} name is empty")
                self.assertTrue(desc and isinstance(desc, str), f"{lang} theme {theme_id} desc is empty")

    def test_formatting_placeholders_consistency(self):
        """Ensure placeholders like {name}, {version}, {port} match across all languages."""
        fmt_pattern = re.compile(r'\{([a-zA-Z0-9_]+)(?::[^\}]+)?\}')
        en_dict = TRANSLATIONS["en"]
        en_placeholders = {
            k: set(fmt_pattern.findall(v))
            for k, v in en_dict.items()
            if isinstance(v, str) and fmt_pattern.search(v)
        }

        for lang in self.EXPECTED_LANGUAGES:
            lang_dict = TRANSLATIONS[lang]
            for key, expected_vars in en_placeholders.items():
                val = lang_dict.get(key)
                self.assertIsNotNone(val, f"Key '{key}' missing in '{lang}'")
                actual_vars = set(fmt_pattern.findall(val))
                self.assertEqual(
                    actual_vars,
                    expected_vars,
                    f"Placeholder mismatch in lang '{lang}', key '{key}': expected {expected_vars}, got {actual_vars}"
                )

    def test_get_text_function(self):
        """Test get_text lookup and fallback behavior."""
        # Valid key
        self.assertEqual(get_text("en", "status_playing"), "Playing")
        self.assertEqual(get_text("zh_TW", "status_playing"), "播放中")
        self.assertEqual(get_text("ja", "status_playing"), "再生中")

        # Fallback on unknown key
        self.assertEqual(get_text("en", "non_existent_key_xyz", default="fallback"), "fallback")

        # Fallback on unknown language (defaults to zh_TW)
        self.assertEqual(get_text("xx_YY", "status_playing"), "播放中")

    def test_get_theme_info_function(self):
        """Test get_theme_info lookup and fallback behavior."""
        name, desc = get_theme_info("en", "glassmorphism")
        self.assertIn("Glassmorphism", name)
        self.assertTrue(len(desc) > 0)

        # Unknown theme returns (theme_id, "")
        name, desc = get_theme_info("en", "unknown_theme_123")
        self.assertEqual(name, "unknown_theme_123")
        self.assertEqual(desc, "")

    def test_all_app_gui_keys_exist_in_all_languages(self):
        """Every self._t('key', ...) key referenced in app_gui.py must exist in all 14 languages."""
        import os
        gui_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app_gui.py")
        with open(gui_path, "r", encoding="utf-8") as f:
            gui_src = f.read()
        used_keys = set(re.findall(r'self\._t\(\s*["\']([^"\']+)["\']', gui_src))
        for lang in self.EXPECTED_LANGUAGES:
            missing = used_keys - set(TRANSLATIONS[lang].keys())
            self.assertEqual(missing, set(), f"Language '{lang}' missing app_gui.py keys: {missing}")

if __name__ == "__main__":
    unittest.main()
