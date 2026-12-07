import unittest
from media_engine import parse_song_and_artist, MediaEngine

class TestMediaEngine(unittest.TestCase):
    def test_parse_standard_artist_dash_title(self):
        """Artist - Title format should be cleanly separated."""
        title, artist = parse_song_and_artist("Alan Walker - Faded", "Alan Walker")
        self.assertEqual(title, "Faded")
        self.assertEqual(artist, "Alan Walker")

    def test_topic_suffix_removal(self):
        """Artist channel ending in ' - Topic' should be cleaned."""
        title, artist = parse_song_and_artist("Fortnight", "Taylor Swift - Topic")
        self.assertEqual(artist, "Taylor Swift")

    def test_clutter_removal_patterns(self):
        """Various YouTube clutter tags should be removed from song titles."""
        cases = [
            ("Song [Official Music Video]", "Song"),
            ("Song (Official Audio)", "Song"),
            ("Song (Lyric Video)", "Song"),
            ("Song [Lyrics]", "Song"),
            ("Song (Visualizer)", "Song"),
            ("Song (Remastered 2021)", "Song"),
            ("Song [MV]", "Song"),
            ("Song (MV)", "Song"),
            ("Song 【MV】", "Song"),
            ("Song 【公式】", "Song"),
            ("Song (full ver.)", "Song"),
            ("Song | Official Music Video", "Song"),
            ("Song // Official Video", "Song"),
        ]
        for raw, expected in cases:
            cleaned_title, _ = parse_song_and_artist(raw, "Artist")
            self.assertEqual(cleaned_title, expected, f"Failed clutter removal for '{raw}'")

    def test_featured_artist_extraction(self):
        """Featured artists in title should be appended to artist string."""
        title, artist = parse_song_and_artist(
            "Fortnight (feat. Post Malone)",
            "Taylor Swift"
        )
        self.assertEqual(title, "Fortnight")
        self.assertIn("Taylor Swift", artist)
        self.assertIn("Post Malone", artist)

        title2, artist2 = parse_song_and_artist(
            "Symphony [ft. Zara Larsson]",
            "Clean Bandit"
        )
        self.assertEqual(title2, "Symphony")
        self.assertIn("Clean Bandit", artist2)
        self.assertIn("Zara Larsson", artist2)

    def test_multilingual_titles(self):
        """Ensure Japanese, Traditional Chinese, and Korean characters parse smoothly."""
        # Japanese
        t1, a1 = parse_song_and_artist("YOASOBI「アイドル」 Official Music Video", "YOASOBI")
        self.assertEqual(t1, "YOASOBI「アイドル」")
        self.assertEqual(a1, "YOASOBI")

        # Traditional Chinese
        t2, a2 = parse_song_and_artist("周杰倫 - 最偉大的作品 (Official MV)", "周杰倫")
        self.assertEqual(t2, "最偉大的作品")
        self.assertEqual(a2, "周杰倫")

        # Korean
        t3, a3 = parse_song_and_artist("NewJeans - Ditto [Official Video]", "NewJeans")
        self.assertEqual(t3, "Ditto")
        self.assertEqual(a3, "NewJeans")

    def test_empty_and_non_string_inputs(self):
        """Gracefully handle None, empty string, and non-string inputs."""
        self.assertEqual(parse_song_and_artist("", ""), ("", ""))
        self.assertEqual(parse_song_and_artist(None, None), ("", ""))
        self.assertEqual(parse_song_and_artist(12345, "Artist"), ("12345", "Artist"))
        self.assertEqual(parse_song_and_artist("Title", 6789), ("Title", "6789"))

    def test_lru_cache_efficiency(self):
        """Verify LRU cache hits for repeated queries."""
        parse_song_and_artist.cache_clear()
        _ = parse_song_and_artist("Cached Song", "Cached Artist")
        _ = parse_song_and_artist("Cached Song", "Cached Artist")
        info = parse_song_and_artist.cache_info()
        self.assertGreaterEqual(info.hits, 1)

    def test_media_engine_initialization(self):
        """Verify MediaEngine initial state."""
        engine = MediaEngine()
        self.assertFalse(engine.is_running)
        self.assertEqual(engine.active_theme, "glassmorphism")
        self.assertEqual(engine.current_data["status"], "Stopped")
        self.assertFalse(engine.current_data["is_playing"])
        self.assertFalse(engine.current_data["has_media"])
        self.assertEqual(engine.current_data["position"], 0)
        self.assertEqual(engine.current_data["duration"], 0)

    def test_media_engine_set_active_theme(self):
        """Changing active theme should update engine and current_data."""
        engine = MediaEngine()
        engine.set_active_theme("keiya")
        self.assertEqual(engine.active_theme, "keiya")
        self.assertEqual(engine.current_data["active_theme"], "keiya")

    def test_hyphenated_titles_and_artists_not_mis_split(self):
        """Hyphenated words like 'Anti-Hero' or 'Jay-Z - Empire State of Mind' must parse cleanly."""
        t1, a1 = parse_song_and_artist("Anti-Hero", "")
        self.assertEqual(t1, "Anti-Hero")
        self.assertEqual(a1, "")

        t2, a2 = parse_song_and_artist("Jay-Z - Empire State of Mind", "Jay-Z")
        self.assertEqual(t2, "Empire State of Mind")
        self.assertEqual(a2, "Jay-Z")

if __name__ == "__main__":
    unittest.main()
