import os
import json
import unittest
from aiohttp.test_utils import AioHTTPTestCase, unittest_run_loop
from aiohttp import web

from server import MediaServer, ALLOWED_THEMES

class DummyMediaEngine:
    def __init__(self):
        self.current_data = {
            "title": "Test Track",
            "artist": "Test Artist",
            "album": "Test Album",
            "status": "Playing",
            "is_playing": True,
            "thumbnail": "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7",
            "position": 42.0,
            "duration": 180.0,
            "has_media": True,
            "updated_at": 123456789.0,
            "active_theme": "cyberpunk"
        }

class TestMediaServer(AioHTTPTestCase):
    async def get_application(self):
        self.dummy_engine = DummyMediaEngine()
        self.media_server = MediaServer(self.dummy_engine, port=11150)
        return self.media_server.app

    @unittest_run_loop
    async def test_dashboard_endpoint(self):
        """GET / should return 200 and serve dashboard.html with no-cache headers."""
        resp = await self.client.get("/")
        self.assertEqual(resp.status, 200)
        self.assertIn("text/html", resp.headers.get("Content-Type", ""))
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))
        text = await resp.text()
        self.assertIn("Real-Time Music Display for OBS", text)

    @unittest_run_loop
    async def test_api_status_endpoint(self):
        """GET /api/status should return current_data as JSON with no-cache headers."""
        resp = await self.client.get("/api/status")
        self.assertEqual(resp.status, 200)
        self.assertIn("application/json", resp.headers.get("Content-Type", ""))
        data = await resp.json()
        self.assertEqual(data["title"], "Test Track")
        self.assertEqual(data["artist"], "Test Artist")
        self.assertEqual(data["active_theme"], "cyberpunk")

    @unittest_run_loop
    async def test_overlay_default_active_theme(self):
        """GET /overlay should use media_engine's active_theme (cyberpunk)."""
        resp = await self.client.get("/overlay")
        self.assertEqual(resp.status, 200)
        text = await resp.text()
        self.assertIn('theme-cyberpunk', text)
        self.assertIn('cyberpunk.css', text)

    @unittest_run_loop
    async def test_overlay_specific_theme(self):
        """GET /overlay?theme=vinyl should render vinyl theme."""
        resp = await self.client.get("/overlay?theme=vinyl")
        self.assertEqual(resp.status, 200)
        text = await resp.text()
        self.assertIn('theme-vinyl', text)
        self.assertIn('vinyl.css', text)

    @unittest_run_loop
    async def test_overlay_invalid_or_malicious_theme(self):
        """Unwhitelisted or path-traversing theme parameters should fall back to safe active theme."""
        resp = await self.client.get("/overlay?theme=../../etc/passwd")
        self.assertEqual(resp.status, 200)
        text = await resp.text()
        self.assertIn('theme-cyberpunk', text)

        resp2 = await self.client.get("/overlay?theme=<script>alert(1)</script>")
        self.assertEqual(resp2.status, 200)
        text2 = await resp2.text()
        self.assertNotIn("<script>alert(1)</script>", text2)
        self.assertIn('theme-cyberpunk', text2)

    @unittest_run_loop
    async def test_static_files(self):
        """GET /static/css/common.css should return 200 and CSS content."""
        resp = await self.client.get("/static/css/common.css")
        self.assertEqual(resp.status, 200)
        self.assertIn("text/css", resp.headers.get("Content-Type", ""))
        text = await resp.text()
        self.assertIn("--standard-font", text)

    @unittest_run_loop
    async def test_websocket_connection_and_broadcast(self):
        """WebSocket client should connect and receive initial media status, and broadcast updates."""
        async with self.client.ws_connect("/ws") as ws:
            # First message on connect is initial current_data
            msg = await ws.receive_json()
            self.assertEqual(msg["title"], "Test Track")

            # Broadcast new track update from server
            update_payload = {"title": "New Broadcast Song", "artist": "Broadcast Artist"}
            await self.media_server.broadcast_media_update(update_payload)

            msg2 = await ws.receive_json()
            self.assertEqual(msg2["title"], "New Broadcast Song")
            self.assertEqual(msg2["artist"], "Broadcast Artist")

    @unittest_run_loop
    async def test_api_themes_and_default_host(self):
        """GET /api/themes should return all 135 themes and server should default to 127.0.0.1."""
        self.assertEqual(self.media_server.host, "127.0.0.1")
        resp = await self.client.get("/api/themes")
        self.assertEqual(resp.status, 200)
        data = await resp.json()
        self.assertEqual(len(data["themes"]), 135)
        self.assertEqual(set(data["themes"]), set(ALLOWED_THEMES))

    @unittest_run_loop
    async def test_glassmorphism_template_is_not_vinyl(self):
        """Default glassmorphism theme should render clean card markup, not vinyl turntable markup."""
        resp = await self.client.get("/overlay?theme=glassmorphism")
        self.assertEqual(resp.status, 200)
        text = await resp.text()
        self.assertIn('theme-glassmorphism', text)
        self.assertNotIn('vinyl-wrapper', text)
        self.assertIn('sound-bars', text)

if __name__ == "__main__":
    unittest.main()
