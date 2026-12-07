import os
import json
import tempfile
import unittest
from unittest.mock import patch

import config

class TestConfig(unittest.TestCase):
    def test_default_config_keys(self):
        """Ensure DEFAULT_CONFIG has all required settings."""
        required_keys = {
            "port",
            "language",
            "resolution_mode",
            "selected_theme",
            "autohide_on_pause",
            "autohide_delay_seconds",
            "marquee_speed",
            "start_minimized"
        }
        self.assertTrue(required_keys.issubset(config.DEFAULT_CONFIG.keys()))

    def test_detect_system_language_valid(self):
        """Ensure detected system language is non-empty and formatted properly."""
        lang = config.detect_system_language()
        self.assertIsInstance(lang, str)
        self.assertGreater(len(lang), 0)

    def test_load_config_nonexistent(self):
        """When config file does not exist, load_config should return defaults."""
        with patch("config.CONFIG_FILE", "/non/existent/path/config.json"):
            cfg = config.load_config()
            self.assertEqual(cfg["port"], config.DEFAULT_CONFIG["port"])
            self.assertEqual(cfg["selected_theme"], config.DEFAULT_CONFIG["selected_theme"])

    def test_load_config_valid(self):
        """When config file exists, load_config should load and merge values."""
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as f:
            test_data = {"port": 12345, "selected_theme": "cyberpunk"}
            json.dump(test_data, f)
            temp_path = f.name

        try:
            with patch("config.CONFIG_FILE", temp_path):
                cfg = config.load_config()
                self.assertEqual(cfg["port"], 12345)
                self.assertEqual(cfg["selected_theme"], "cyberpunk")
                # Defaults should be preserved for missing keys
                self.assertEqual(cfg["autohide_on_pause"], config.DEFAULT_CONFIG["autohide_on_pause"])
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_load_config_corrupted_json(self):
        """When config file is malformed JSON, load_config should fallback gracefully."""
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as f:
            f.write("{ invalid json !!!")
            temp_path = f.name

        try:
            with patch("config.CONFIG_FILE", temp_path):
                cfg = config.load_config()
                self.assertEqual(cfg, config.DEFAULT_CONFIG)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_load_config_non_dict_json(self):
        """When config file contains a JSON list or primitive instead of an object."""
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as f:
            json.dump(["item1", "item2"], f)
            temp_path = f.name

        try:
            with patch("config.CONFIG_FILE", temp_path):
                cfg = config.load_config()
                self.assertEqual(cfg, config.DEFAULT_CONFIG)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_save_and_load_roundtrip(self):
        """Verify save_config writes file atomically and load_config reads it back."""
        temp_dir = tempfile.mkdtemp()
        temp_path = os.path.join(temp_dir, "test_config.json")

        try:
            with patch("config.CONFIG_FILE", temp_path):
                custom = config.DEFAULT_CONFIG.copy()
                custom["port"] = 19999
                custom["selected_theme"] = "pixel"
                config.save_config(custom)

                self.assertTrue(os.path.exists(temp_path))
                loaded = config.load_config()
                self.assertEqual(loaded["port"], 19999)
                self.assertEqual(loaded["selected_theme"], "pixel")
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            if os.path.exists(temp_dir):
                os.rmdir(temp_dir)

    def test_load_config_invalid_port_range_clamped(self):
        """Out-of-range port values in config.json should fall back to default port."""
        for bad_port in (80, -1, 70000, "not-a-port"):
            with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as f:
                json.dump({"port": bad_port}, f)
                temp_path = f.name
            try:
                with patch("config.CONFIG_FILE", temp_path):
                    cfg = config.load_config()
                    self.assertEqual(cfg["port"], config.DEFAULT_CONFIG["port"])
                    self.assertFalse(cfg["allow_lan"])
            finally:
                if os.path.exists(temp_path):
                    os.remove(temp_path)

    def test_concurrent_save_config_thread_safe(self):
        """Concurrent save_config calls from multiple threads must not raise or corrupt JSON."""
        import threading
        temp_dir = tempfile.mkdtemp()
        temp_path = os.path.join(temp_dir, "concurrent_config.json")
        errors = []
        try:
            with patch("config.CONFIG_FILE", temp_path):
                def _worker(idx):
                    try:
                        for i in range(10):
                            c = config.DEFAULT_CONFIG.copy()
                            c["port"] = 12000 + idx * 10 + i
                            config.save_config(c)
                    except Exception as e:
                        errors.append(e)

                threads = [threading.Thread(target=_worker, args=(t,)) for t in range(4)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                self.assertEqual(errors, [])
                loaded = config.load_config()
                self.assertTrue(12000 <= loaded["port"] <= 12040)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            if os.path.exists(temp_dir):
                os.rmdir(temp_dir)

if __name__ == "__main__":
    unittest.main()
