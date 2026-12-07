import asyncio
import os
import sys
import json
from aiohttp import web

from themes_manifest import ALLOWED_THEMES, THEME_IDS


@web.middleware
async def _static_cache_middleware(request, handler):
    response = await handler(request)
    if request.path.startswith("/static/") and response.status == 200:
        if "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "public, max-age=3600"
    return response


class MediaServer:
    def __init__(self, media_engine, port=11150, host="127.0.0.1"):
        self.media_engine = media_engine
        self.port = port
        self.host = host
        self.app = web.Application(middlewares=[_static_cache_middleware])
        self.runner = None
        self.site = None
        self.ws_clients = set()
        self.is_running = False
        self._template_cache = {}
        self._theme_template_cache = {}
        self._is_frozen = getattr(sys, 'frozen', False)

        if self._is_frozen:
            bundle_dir = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
            self.base_dir = bundle_dir if os.path.exists(os.path.join(bundle_dir, "templates")) else os.path.dirname(sys.executable)
        else:
            self.base_dir = os.path.dirname(os.path.abspath(__file__))

        self._setup_routes()

    def _get_media_snapshot(self):
        if not self.media_engine:
            return {}
        if hasattr(self.media_engine, "get_current_data_snapshot"):
            return self.media_engine.get_current_data_snapshot()
        if hasattr(self.media_engine, "current_data"):
            return dict(self.media_engine.current_data)
        return {}

    def _get_template(self, name):
        """Returns in-memory cached template content to eliminate blocking disk I/O on async loop."""
        if name not in self._template_cache:
            path = os.path.join(self.base_dir, "templates", name)
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        self._template_cache[name] = f.read()
                except Exception:
                    self._template_cache[name] = None
            else:
                self._template_cache[name] = None
        return self._template_cache[name]

    def _setup_routes(self):
        # Static files
        static_dir = os.path.join(self.base_dir, "static")
        os.makedirs(static_dir, exist_ok=True)
        self.app.router.add_static("/static/", static_dir, name="static")

        # HTML Routes
        self.app.router.add_get("/", self._handle_dashboard)
        self.app.router.add_get("/overlay", self._handle_overlay)

        # API & WebSocket Routes
        self.app.router.add_get("/api/status", self._handle_api_status)
        self.app.router.add_get("/api/themes", self._handle_api_themes)
        self.app.router.add_get("/ws", self._handle_websocket)

    def _no_cache_headers(self):
        return {
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }

    async def _handle_dashboard(self, request):
        content = self._get_template("dashboard.html")
        if content is not None:
            return web.Response(text=content, content_type="text/html", headers=self._no_cache_headers())
        return web.Response(text="<h1>Dashboard Not Found</h1>", content_type="text/html", status=404)

    def _get_theme_template(self, theme):
        """Returns theme HTML template content using an mtime-validated in-memory cache."""
        if not theme or theme not in ALLOWED_THEMES:
            theme = "glassmorphism"

        if self._is_frozen and theme in self._theme_template_cache:
            return self._theme_template_cache[theme][1]

        path = os.path.join(self.base_dir, "static", "templates", f"{theme}.html")
        expected_dir = os.path.abspath(os.path.join(self.base_dir, "static", "templates"))
        real_path = os.path.abspath(path)
        try:
            if os.path.commonpath([expected_dir, real_path]) != expected_dir:
                return ""
        except ValueError:
            return ""

        try:
            mtime = os.path.getmtime(real_path)
        except OSError:
            return ""

        cached = self._theme_template_cache.get(theme)
        if cached and cached[0] == mtime:
            return cached[1]

        try:
            with open(real_path, "r", encoding="utf-8") as f:
                content = f.read()
            self._theme_template_cache[theme] = (mtime, content)
            return content
        except Exception:
            return ""

    async def _handle_overlay(self, request):
        content = self._get_template("overlay.html")
        if content is not None:
            theme = request.query.get("theme", "").strip()
            snapshot = self._get_media_snapshot()
            active_theme = snapshot.get("active_theme", "glassmorphism")

            if not theme or theme in ("active", "global"):
                theme = active_theme

            # Whitelist validation to prevent XSS and path traversal
            if theme not in ALLOWED_THEMES:
                theme = active_theme
                if theme not in ALLOWED_THEMES:
                    theme = "glassmorphism"

            initial_html = self._get_theme_template(theme)
            safe_theme_json = json.dumps(theme)
            rendered = (
                content
                .replace('"{{THEME}}"', safe_theme_json)
                .replace("{{THEME}}", theme)
                .replace("{{INITIAL_TEMPLATE}}", initial_html)
            )
            return web.Response(text=rendered, content_type="text/html", headers=self._no_cache_headers())
        return web.Response(text="<h1>Overlay Not Found</h1>", content_type="text/html", status=404)

    async def _handle_api_status(self, request):
        data = self._get_media_snapshot()
        return web.json_response(data, headers=self._no_cache_headers())

    async def _handle_api_themes(self, request):
        return web.json_response({"themes": THEME_IDS}, headers=self._no_cache_headers())

    async def _handle_websocket(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.ws_clients.add(ws)

        # Send current media state immediately on connect
        try:
            data = self._get_media_snapshot()
            await ws.send_str(json.dumps(data))
        except Exception:
            pass

        try:
            async for msg in ws:
                pass
        finally:
            self.ws_clients.discard(ws)

        return ws

    async def broadcast_media_update(self, data):
        if not self.ws_clients:
            return
        payload = json.dumps(data)
        clients = list(self.ws_clients)

        async def _safe_send(client):
            try:
                await client.send_str(payload)
                return None
            except Exception:
                return client

        # Broadcast concurrently across all connected OBS browser sources
        results = await asyncio.gather(*[_safe_send(ws) for ws in clients], return_exceptions=True)
        for r in results:
            if isinstance(r, web.WebSocketResponse):
                self.ws_clients.discard(r)

    async def start(self):
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        self.is_running = True
        print(f"[Server] Media Server running at http://{self.host}:{self.port}")

    async def stop(self):
        self.is_running = False
        clients = list(self.ws_clients)
        self.ws_clients.clear()
        if clients:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*(ws.close() for ws in clients), return_exceptions=True),
                    timeout=0.8
                )
            except Exception:
                pass

        if self.site:
            try:
                await self.site.stop()
            except Exception:
                pass
            self.site = None
        if self.runner:
            try:
                await self.runner.cleanup()
            except Exception:
                pass
            self.runner = None
        print("[Server] Server stopped successfully")
