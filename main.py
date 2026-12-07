import asyncio
import threading
import sys
import os
import socket
import faulthandler

from config import load_config, save_config
from media_engine import MediaEngine
from server import MediaServer
from app_gui import AppGUI


class AppCoordinator:
    def __init__(self, crash_log=None):
        self.config = load_config()
        self._crash_log = crash_log
        self.loop = None
        self._loop_ready = threading.Event()
        self.async_thread = None
        self.media_engine = None
        self.server = None
        self.gui = None
        self._shutting_down = False
        self._shutdown_lock = threading.Lock()
        self._server_status = (None, self.config.get("port", 11150), "")

    def _bind_host(self):
        return "0.0.0.0" if self.config.get("allow_lan", False) else "127.0.0.1"

    def start(self):
        # Initialize media engine & HTTP/WS server and launch background loop FIRST
        # so OBS Browser Sources connect immediately (<350ms) while GUI builds.
        self.media_engine = MediaEngine(on_update_callback=self._on_media_update)
        self.media_engine.set_active_theme(self.config.get("selected_theme", "glassmorphism"))
        self.server = MediaServer(
            self.media_engine,
            port=self.config.get("port", 11150),
            host=self._bind_host(),
        )

        self.async_thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self.async_thread.start()

        # Initialize GUI on main thread
        self.gui = AppGUI(
            config=self.config,
            on_port_change_callback=self._on_port_changed,
            on_theme_change_callback=self._on_theme_changed,
            on_exit_callback=self._shutdown,
            on_lan_change_callback=self._on_lan_changed,
        )

        # Sync initial server health & media snapshot to GUI once built
        online, port_num, err = self._server_status
        if online is not None:
            self.gui.set_server_status(online, port_num, err)
        initial_media = self.media_engine.get_current_data_snapshot()
        if initial_media.get("has_media"):
            self.gui.update_media_display(initial_media)

        try:
            self.gui.mainloop()
        finally:
            self._shutdown()
            if self._crash_log:
                try:
                    self._crash_log.flush()
                    self._crash_log.close()
                except Exception:
                    pass
            os._exit(0)

    def _run_async_loop(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self._loop_ready.set()

        async def main_tasks():
            try:
                await self.server.start()
                self._server_status = (True, self.server.port, "")
                if self.gui:
                    self.gui.set_server_status(True, self.server.port, "")
            except Exception as e:
                print(f"[Server] Failed to start on {self.server.host}:{self.server.port}: {e}")
                self._server_status = (False, self.server.port, str(e))
                if self.gui:
                    self.gui.set_server_status(False, self.server.port, str(e))
            # Always keep monitoring loop alive so GUI port changes can recover cleanly
            await self.media_engine.start_monitoring(poll_interval=0.5)

        try:
            self.loop.run_until_complete(main_tasks())
        except Exception as e:
            print(f"[AsyncLoop] Exited with exception: {e}")

    async def _on_media_update(self, data):
        # Broadcast to websockets
        if self.server and self.server.is_running:
            await self.server.broadcast_media_update(data)
        # Update GUI
        if self.gui:
            self.gui.update_media_display(data)

    def _on_theme_changed(self, theme_id):
        self.config["selected_theme"] = theme_id
        save_config(self.config)
        if self.media_engine:
            self.media_engine.set_active_theme(theme_id)
        if self._loop_ready.is_set() and self.loop and self.loop.is_running() and self.server:
            async def broadcast_theme():
                payload = self.media_engine.get_current_data_snapshot()
                payload["theme_changed"] = True
                payload["reload"] = True
                await self.server.broadcast_media_update(payload)
            asyncio.run_coroutine_threadsafe(broadcast_theme(), self.loop)

    def _restart_server_async(self, new_host, new_port, callback=None):
        if not self._loop_ready.wait(timeout=2.0) or not self.loop or not self.loop.is_running() or not self.server:
            if callback:
                callback(False, "Server event loop is not ready.")
            return

        async def restart_srv():
            old_port = self.server.port
            old_host = self.server.host
            was_running = self.server.is_running

            if was_running and new_port == old_port and new_host == old_host:
                if callback:
                    callback(True, "")
                return

            # Pre-test socket binding when changing port (or when currently offline)
            if (not was_running) or (new_port != old_port):
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                        s.settimeout(0.5)
                        s.bind((new_host, new_port))
                except Exception as e:
                    if callback:
                        callback(False, f"Port {new_port} is already in use: {e}")
                    return

            try:
                if was_running:
                    await self.server.stop()
                self.server.host = new_host
                self.server.port = new_port
                await self.server.start()
                self.config["port"] = new_port
                self.config["allow_lan"] = (new_host == "0.0.0.0")
                save_config(self.config)
                self._server_status = (True, new_port, "")
                if self.gui:
                    self.gui.set_server_status(True, new_port, "")
                if callback:
                    callback(True, "")
            except Exception as e:
                # Roll back to previous working bind
                self.server.host = old_host
                self.server.port = old_port
                if was_running:
                    try:
                        await self.server.start()
                        self._server_status = (True, old_port, "")
                    except Exception:
                        self._server_status = (False, old_port, str(e))
                if self.gui:
                    self.gui.set_server_status(*self._server_status)
                if callback:
                    callback(False, f"Failed to start server on {new_host}:{new_port}: {e}")

        asyncio.run_coroutine_threadsafe(restart_srv(), self.loop)

    def _on_port_changed(self, new_port, callback=None):
        self._restart_server_async(self._bind_host(), new_port, callback)

    def _on_lan_changed(self, allow_lan, callback=None):
        new_host = "0.0.0.0" if allow_lan else "127.0.0.1"
        self._restart_server_async(new_host, self.server.port if self.server else self.config.get("port", 11150), callback)

    def _shutdown(self):
        with self._shutdown_lock:
            if self._shutting_down:
                return
            self._shutting_down = True

        save_config(self.config)
        if self.media_engine:
            self.media_engine.stop_monitoring()
        if self.loop and self.loop.is_running() and self.server:
            try:
                future = asyncio.run_coroutine_threadsafe(self.server.stop(), self.loop)
                future.result(timeout=1.2)
            except Exception:
                pass
        if self.loop and self.loop.is_running():
            try:
                self.loop.call_soon_threadsafe(self.loop.stop)
            except Exception:
                pass


def _enable_crash_logging():
    try:
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        log_file = open(os.path.join(base, "crash.log"), "a", encoding="utf-8")
        faulthandler.enable(file=log_file, all_threads=True)
        return log_file
    except Exception:
        return None


def main():
    crash_log = _enable_crash_logging()
    coordinator = AppCoordinator(crash_log=crash_log)
    coordinator.start()


if __name__ == "__main__":
    main()
