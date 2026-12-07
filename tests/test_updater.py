import os
import zipfile
import tempfile
import unittest

from updater import (
    APP_VERSION,
    parse_version_tuple,
    is_newer_version,
    is_frozen,
    is_git_repo,
    extract_and_validate_zip,
    validate_download_url,
    build_frozen_update_script,
)

class TestUpdater(unittest.TestCase):
    def test_parse_version_tuple(self):
        """Verify version strings are correctly parsed into comparable integer tuples."""
        self.assertEqual(parse_version_tuple("v1.3.7"), (1, 3, 7))
        self.assertEqual(parse_version_tuple("1.0.0"), (1, 0, 0))
        self.assertEqual(parse_version_tuple("v2.1"), (2, 1, 0))
        self.assertEqual(parse_version_tuple("v1.3.7-windows"), (1, 3, 7))
        self.assertEqual(parse_version_tuple("v0.0.1"), (0, 0, 1))
        self.assertEqual(parse_version_tuple(""), (0, 0, 0))
        self.assertEqual(parse_version_tuple(None), (0, 0, 0))

    def test_is_newer_version(self):
        """Verify semantic version comparison logic."""
        self.assertTrue(is_newer_version("v1.3.8", "v1.3.7"))
        self.assertTrue(is_newer_version("v2.0.0", "v1.3.7"))
        self.assertTrue(is_newer_version("v1.4.0", "v1.3.9"))
        self.assertFalse(is_newer_version("v1.3.7", "v1.3.7"))
        self.assertFalse(is_newer_version("v1.3.6", "v1.3.7"))
        self.assertFalse(is_newer_version("v1.2.9", "v1.3.0"))

    def test_is_frozen(self):
        """is_frozen() should return a boolean."""
        self.assertIsInstance(is_frozen(), bool)

    def test_is_git_repo(self):
        """is_git_repo() should return True for the project workspace."""
        workspace_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(is_git_repo(workspace_dir))
        # Non-repo folder should return False
        temp_dir = tempfile.mkdtemp()
        try:
            self.assertFalse(is_git_repo(temp_dir))
        finally:
            os.rmdir(temp_dir)

    def test_extract_and_validate_zip_valid(self):
        """A valid ZIP archive should extract successfully and locate the executable."""
        temp_dir = tempfile.mkdtemp()
        zip_path = os.path.join(temp_dir, "test_valid.zip")
        extract_dir = os.path.join(temp_dir, "extracted")

        try:
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("OBSMusicDisplay.exe", b"fake binary executable")
                zf.writestr("templates/overlay.html", b"<html></html>")

            root_dir = extract_and_validate_zip(zip_path, extract_dir)
            self.assertTrue(os.path.exists(os.path.join(root_dir, "OBSMusicDisplay.exe")))
            self.assertTrue(os.path.exists(os.path.join(root_dir, "templates", "overlay.html")))
        finally:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_extract_and_validate_zip_corrupted(self):
        """A corrupted ZIP file should raise a RuntimeError upon CRC / integrity check."""
        temp_dir = tempfile.mkdtemp()
        zip_path = os.path.join(temp_dir, "test_corrupted.zip")
        extract_dir = os.path.join(temp_dir, "extracted")

        try:
            with open(zip_path, "wb") as f:
                f.write(b"not a valid zip file format")

            with self.assertRaises(Exception):
                extract_and_validate_zip(zip_path, extract_dir)
        finally:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_extract_and_validate_zip_path_traversal_protection(self):
        """A malicious ZIP containing relative path traversal (Zip Slip) must be rejected."""
        temp_dir = tempfile.mkdtemp()
        zip_path = os.path.join(temp_dir, "test_malicious.zip")
        extract_dir = os.path.join(temp_dir, "extracted")

        try:
            with zipfile.ZipFile(zip_path, "w") as zf:
                # Add a malicious entry attempting to escape extract_dir
                zf.writestr("../../evil.txt", b"evil payload")

            with self.assertRaises(RuntimeError) as ctx:
                extract_and_validate_zip(zip_path, extract_dir)
            self.assertIn("危險的 ZIP 路徑遍歷項目", str(ctx.exception))
            # Verify evil.txt was NOT extracted
            self.assertFalse(os.path.exists(os.path.join(temp_dir, "evil.txt")))
        finally:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_prerelease_version_ordering(self):
        """Stable release must sort newer than pre-release of the same core version."""
        self.assertFalse(is_newer_version("v1.5.0-beta.1", "v1.5.0"))
        self.assertTrue(is_newer_version("v1.5.0", "v1.5.0-beta.1"))
        self.assertTrue(is_newer_version("v1.5.0-beta.2", "v1.5.0-beta.1"))

    def test_validate_download_url_security(self):
        """Only HTTPS GitHub release URLs should be accepted."""
        self.assertTrue(validate_download_url("https://github.com/tokihorokeiya/musicDisplayObs/releases/download/v1.5.0/app.zip"))
        self.assertTrue(validate_download_url("https://objects.githubusercontent.com/some/asset.zip"))
        with self.assertRaises(ValueError):
            validate_download_url("http://github.com/insecure.zip")
        with self.assertRaises(ValueError):
            validate_download_url("https://evil.example.com/payload.zip")

    def test_frozen_update_script_utf8_and_error_check(self):
        """Generated batch updater must set UTF-8 codepage, avoid delayed expansion, and check robocopy errors."""
        script = build_frozen_update_script(r"C:\Temp\使用者\obs_extract", r"C:\Apps\OBS!Music", 12345)
        self.assertIn("chcp 65001 >nul", script)
        self.assertNotIn("enabledelayedexpansion", script.lower())
        self.assertIn("if errorlevel 8", script)

if __name__ == "__main__":
    unittest.main()
