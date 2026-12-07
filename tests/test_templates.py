import os
import unittest
import re
from server import ALLOWED_THEMES
from app_gui import THEME_IDS
from i18n import TRANSLATIONS

class TestTemplatesAndThemes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.templates_dir = os.path.join(cls.base_dir, "static", "templates")
        cls.css_dir = os.path.join(cls.base_dir, "static", "css", "themes")
        cls.previews_dir = os.path.join(cls.base_dir, "static", "previews")

    def test_theme_list_consistency(self):
        """Verify that server, GUI, and i18n all recognize the exact same 135 themes."""
        server_themes = set(ALLOWED_THEMES)
        gui_themes = set(THEME_IDS)
        i18n_themes = set(TRANSLATIONS["en"]["themes"].keys())

        self.assertEqual(server_themes, gui_themes, "Mismatch between server and GUI themes")
        self.assertEqual(server_themes, i18n_themes, "Mismatch between server and i18n themes")
        self.assertEqual(len(server_themes), 135, "Expected exactly 135 themes")

    def test_all_html_templates_exist(self):
        """Verify that each theme has a corresponding HTML template file."""
        for theme in ALLOWED_THEMES:
            path = os.path.join(self.templates_dir, f"{theme}.html")
            self.assertTrue(os.path.isfile(path), f"Missing HTML template for theme: {theme}")
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertGreater(len(content.strip()), 0, f"Template {theme}.html is empty")

    def test_all_css_themes_exist(self):
        """Verify that each theme has a corresponding CSS stylesheet."""
        for theme in ALLOWED_THEMES:
            path = os.path.join(self.css_dir, f"{theme}.css")
            self.assertTrue(os.path.isfile(path), f"Missing CSS file for theme: {theme}")
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertGreater(len(content.strip()), 0, f"CSS file {theme}.css is empty")

    def test_all_preview_images_exist(self):
        """Verify that each theme has a corresponding PNG preview image."""
        for theme in ALLOWED_THEMES:
            path = os.path.join(self.previews_dir, f"{theme}.png")
            self.assertTrue(os.path.isfile(path), f"Missing preview PNG for theme: {theme}")
            self.assertGreater(os.path.getsize(path), 0, f"Preview PNG for {theme} is 0 bytes")

    def test_html_template_dom_elements(self):
        """Verify that all templates contain the essential DOM elements expected by overlay.js."""
        # Note: 'cassette' is intentionally a vintage tape spool design without album artwork
        themes_without_cover = {"cassette"}

        for theme in ALLOWED_THEMES:
            path = os.path.join(self.templates_dir, f"{theme}.html")
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()

            self.assertTrue(
                'id="widget-card"' in content or "id='widget-card'" in content,
                f"Theme {theme} is missing id='widget-card'"
            )
            self.assertTrue(
                'id="track-title"' in content or "id='track-title'" in content,
                f"Theme {theme} is missing id='track-title'"
            )
            self.assertTrue(
                'id="artist-name"' in content or "id='artist-name'" in content,
                f"Theme {theme} is missing id='artist-name'"
            )
            if theme not in themes_without_cover:
                has_cover = (
                    'id="cover-img"' in content or "id='cover-img'" in content or
                    'id="vinyl-center-img"' in content or "id='vinyl-center-img'" in content
                )
                self.assertTrue(has_cover, f"Theme {theme} is missing cover image element")
            self.assertTrue(
                'id="progress-fill"' in content or "id='progress-fill'" in content,
                f"Theme {theme} is missing id='progress-fill'"
            )

if __name__ == "__main__":
    unittest.main()
