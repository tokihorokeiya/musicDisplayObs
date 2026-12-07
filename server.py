import asyncio
import os
import sys
import json
from aiohttp import web

ALLOWED_THEMES = {
    "glassmorphism", "cyberpunk", "vinyl", "minimal_pill", "cassette",
    "broadcast", "cute_kawaii", "spotify", "lofi_cozy", "dynamic_island",
    "minimalism", "swiss", "editorial", "hand_drawn", "retro",
    "pixel", "flat", "eight_bit", "bento", "belmore",
    "shizuru", "nyaru", "keiya",
    "glass_prism", "glass_aurora", "glass_obsidian",
    "cyber_katana", "cyber_corp", "cyber_outrun",
    "vinyl_picture", "vinyl_walnut", "vinyl_floating",
    "pill_air", "pill_split", "pill_edgeglow",
    "cass_clear", "cass_citypop", "cass_boombox",
    "bc_news", "bc_esports", "bc_f1",
    "kawaii_milk", "kawaii_magic", "kawaii_tama",
    "player_ambient", "player_lossless", "player_slice",
    "lofi_rain", "lofi_receipt", "lofi_polaroid",
    "di_wave", "di_daylight", "di_notch",
    "min_gallery", "min_hairline", "min_zen",
    "swiss_bauhaus", "swiss_red", "swiss_timetable",
    "ed_vogue", "ed_bookplate", "ed_film",
    "hd_notebook", "hd_watercolor", "hd_chalkboard",
    "retro_silver", "retro_nixie", "retro_sunset",
    "px_rpg", "px_cozy", "px_shmup",
    "flat_brutal", "flat_popart", "flat_pastel",
    "bit8_dmg", "bit8_famicom", "bit8_tracker",
    "bento_light", "bento_synth", "bento_obsidian",
    "euro_noir", "euro_coaster", "euro_matchbox",
    "pw_ivory", "pw_moonphase", "pw_botanical",
    "cat_patisserie", "cat_locket", "cat_minimal",
    "kn_aegis", "kn_cockpit", "kn_relic",
    "euro_1789_ivory", "euro_1789_officer", "euro_1789_split",
    "cat_diary", "cat_perfume", "cat_argyle",
    "pw_astro_split", "pw_kimono", "pw_lunar_bar",
    "arcade_pop_graph", "arcade_pop_houndstooth", "arcade_pop_cloud",
    "witch_astrolabe", "witch_moonbird", "witch_observatory",
    "royal_tartan_sash", "royal_ivory_parlor", "royal_velvet_beret",
    "xmas_holly_velvet", "xmas_snowglobe", "xmas_gingerbread",
    "xmas_nordic_knit", "xmas_silent_night", "xmas_pixel_santa",
    "pom_fluffy_trio", "pom_y2k_denim", "pom_split_monochrome",
    "pom_pastel_pill", "pom_chrome_fur",
    "liquid_glass_cloud", "liquid_glass_bubble", "liquid_glass_dewdrop",
    "bubble_soap_iridescent", "bubble_aqua_cluster", "bubble_glass_thought",
    "bubble_soda_fizz", "bubble_pastel_boba",
    "cny_lantern_crimson", "cny_cloud_porcelain", "cny_firecracker_festive",
    "cny_taiwan_sheep_couplet", "cny_pingxi_skylantern", "cny_taiwan_majolica_sheep"
}

class MediaServer:
    def __init__(self, media_engine, port=11150):
        self.media_engine = media_engine
        self.port = port
        self.app = web.Application()
        self.runner = None
        self.site = None
        self.ws_clients = set()
        self.is_running = False
        self._template_cache = {}

        if getattr(sys, 'frozen', False):
            bundle_dir = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
            self.base_dir = bundle_dir if os.path.exists(os.path.join(bundle_dir, "templates")) else os.path.dirname(sys.executable)
        else:
            self.base_dir = os.path.dirname(os.path.abspath(__file__))

        self._setup_routes()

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
        """Returns theme HTML template content directly from disk to prevent stale caching."""
        if not theme or theme not in ALLOWED_THEMES:
            theme = "glassmorphism"
        path = os.path.join(self.base_dir, "static", "templates", f"{theme}.html")
        # Ensure path is safely within the static/templates directory
        expected_dir = os.path.abspath(os.path.join(self.base_dir, "static", "templates"))
        real_path = os.path.abspath(path)
        try:
            if os.path.commonpath([expected_dir, real_path]) != expected_dir:
                return ""
        except ValueError:
            return ""
        if os.path.exists(real_path):
            try:
                with open(real_path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                return ""
        return ""

    async def _handle_overlay(self, request):
        content = self._get_template("overlay.html")
        if content is not None:
            theme = request.query.get("theme", "").strip()
            active_theme = "glassmorphism"
            if self.media_engine and hasattr(self.media_engine, "current_data"):
                active_theme = self.media_engine.current_data.get("active_theme", "glassmorphism")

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
        data = self.media_engine.current_data if (self.media_engine and hasattr(self.media_engine, "current_data")) else {}
        return web.json_response(data, headers=self._no_cache_headers())

    async def _handle_websocket(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.ws_clients.add(ws)

        # Send current media state immediately on connect
        try:
            data = self.media_engine.current_data if (self.media_engine and hasattr(self.media_engine, "current_data")) else {}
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
        self.site = web.TCPSite(self.runner, "0.0.0.0", self.port)
        await self.site.start()
        self.is_running = True
        print(f"[Server] Media Server running at http://localhost:{self.port}")

    async def stop(self):
        self.is_running = False
        for ws in list(self.ws_clients):
            await ws.close()
        self.ws_clients.clear()

        if self.site:
            await self.site.stop()
        if self.runner:
            await self.runner.cleanup()
        print("[Server] Server stopped successfully")
