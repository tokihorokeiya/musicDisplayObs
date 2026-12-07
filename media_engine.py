import logging
import asyncio
import base64
import hashlib
import threading
import time
import datetime
import re
from functools import lru_cache

logger = logging.getLogger("MediaEngine")

# Lazy-loaded WinRT references (avoids ~240ms import stall on GUI main thread)
_WINSDK_LOADED = False
_WINSDK_IMPORT_LOCK = threading.Lock()
MediaManager = None
PlaybackStatus = None
DataReader = None


def _ensure_winsdk():
    global _WINSDK_LOADED, MediaManager, PlaybackStatus, DataReader
    if _WINSDK_LOADED:
        return True
    with _WINSDK_IMPORT_LOCK:
        if _WINSDK_LOADED:
            return True
        try:
            from winsdk.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as _MediaManager,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as _PlaybackStatus,
            )
            from winsdk.windows.storage.streams import DataReader as _DataReader
            MediaManager = _MediaManager
            PlaybackStatus = _PlaybackStatus
            DataReader = _DataReader
            _WINSDK_LOADED = True
            return True
        except Exception as e:
            logger.debug(f"Failed to import winsdk: {e}")
            return False


# Pre-compiled regex patterns for high-throughput string cleaning & extraction
RE_TOPIC = re.compile(r'\s*-\s*Topic$', re.IGNORECASE)
CLUTTER_PATTERNS = [
    re.compile(r'\s*[\(\[\{【](?:official\s+)?(?:music\s+video|video|audio|lyric\s+video|lyrics|visualizer|mv|hd|4k|remastered(?:\s*\d+)?|performance\s+video|live|official)[\)\]\}】]', re.IGNORECASE),
    re.compile(r'\s*[\(\[\{【](?:full\s+ver\.|full\s+version|mv)[\)\]\}】]', re.IGNORECASE),
    re.compile(r'\s*[/\\|]*\s*Official\s+(?:Music\s+)?Video\s*$', re.IGNORECASE),
    re.compile(r'\s*[/\\|]*\s*Official\s+Audio\s*$', re.IGNORECASE),
    re.compile(r'\s*【(?:公式|公式MV|MV)】\s*$', re.IGNORECASE),
    re.compile(r'\s*\[MV\]\s*$', re.IGNORECASE),
    re.compile(r'\s*\(MV\)\s*$', re.IGNORECASE)
]
# Require whitespace around ASCII hyphen so hyphenated words ("Anti-Hero", "Jay-Z - Song") aren't split mid-word
RE_DASH = re.compile(r'^(.+?)(?:\s+-\s+|\s*[\u2013\u2014]\s*)(.+)$')
RE_FEAT = re.compile(r'[\(\[\{]?\s*(?:feat\.|ft\.|featuring)\s*([^\)\]\}]+)[\)\]\}]?', re.IGNORECASE)
RE_SPACES = re.compile(r'\s{2,}')

@lru_cache(maxsize=256)
def parse_song_and_artist(raw_title, raw_artist):
    """
    Intelligently extracts clean song title and all artists/singers (including collaborations and features)
    from YouTube and YouTube Music metadata.
    Memoized with LRU cache for O(1) instantaneous lookups during polling.
    """
    if not raw_title:
        return "", str(raw_artist or "").strip()
        
    title = str(raw_title).strip()
    artist = str(raw_artist or "").strip()

    # 1. Clean "- Topic" from artist channel names (YouTube Music auto-generated)
    artist = RE_TOPIC.sub('', artist)

    # 2. Strip common YouTube video junk from title
    for cp in CLUTTER_PATTERNS:
        title = cp.sub('', title)
    title = title.strip()

    # 3. Check for "Artist(s) - Title" format (very common in YouTube music videos)
    dash_match = RE_DASH.match(title)
    extracted_artist = ""
    extracted_title = title

    if dash_match:
        part1 = dash_match.group(1).strip()
        part2 = dash_match.group(2).strip()

        # Check if part1 contains the artist or if artist matches part1
        if artist and (artist.lower() in part1.lower() or part1.lower() in artist.lower()):
            # Part 1 often has multiple artists! e.g. artist="Taylor Swift", part1="Taylor Swift, Post Malone"
            extracted_artist = part1
            extracted_title = part2
        elif not artist:
            extracted_artist = part1
            extracted_title = part2
        elif len(part1.split()) <= 8:
            # If artist is a record label or channel name, prefer part1 if it has collaboration indicators
            part1_lower = part1.lower()
            if any(w in part1_lower for w in ('feat', 'ft.', '&', ' x ', 'with', ',', '/')):
                extracted_artist = part1
                extracted_title = part2

    if extracted_artist:
        artist = extracted_artist
        title = extracted_title

    # 4. Check for featured artists in the title: e.g. "Fortnight (feat. Post Malone)"
    feat_match = RE_FEAT.search(title)
    if feat_match:
        featured = feat_match.group(1).strip()
        # If featured artist is not already in artist string
        if featured.lower() not in artist.lower():
            if artist:
                artist = f"{artist} ft. {featured}"
            else:
                artist = f"ft. {featured}"
        # Remove the feat segment from the title
        title = RE_FEAT.sub('', title).strip()

    # Clean double spaces
    title = RE_SPACES.sub(' ', title).strip()
    artist = RE_SPACES.sub(' ', artist).strip()

    return title, artist


class MediaEngine:
    def __init__(self, on_update_callback=None):
        self.on_update_callback = on_update_callback
        self.active_theme = "glassmorphism"
        self._data_lock = threading.Lock()
        self.current_data = {
            "title": "",
            "artist": "",
            "album": "",
            "status": "Stopped",
            "is_playing": False,
            "thumbnail": "",
            "position": 0,
            "duration": 0,
            "has_media": False,
            "updated_at": 0,
            "active_theme": self.active_theme
        }
        self.is_running = False
        self._last_broadcast_time = 0
        self._last_smooth_pos = 0.0
        self._last_smooth_song = ""
        self._media_manager = None
        self._cached_track_key = None
        self._cached_thumbnail_b64 = ""
        self._cached_thumbnail_hash = ""
        self._prev_track_thumb_hash = ""
        self._transition_thumb_updated = False
        self._track_change_time = 0.0
        self._last_thumb_periodic_check = 0.0
        self._active_session_app = None

    def set_active_theme(self, theme_id):
        """Updates active theme for dynamic overlay updates (thread-safe)."""
        with self._data_lock:
            self.active_theme = theme_id
            self.current_data["active_theme"] = theme_id

    def get_current_data_snapshot(self):
        """Returns a shallow copy of current_data safely across threads."""
        with self._data_lock:
            return dict(self.current_data)

    async def _extract_thumbnail(self, thumbnail_stream_ref):
        if not thumbnail_stream_ref or not _ensure_winsdk():
            return "", ""
        stream = None
        reader = None
        try:
            stream = await thumbnail_stream_ref.open_read_async()
            if not stream:
                return "", ""
            size = stream.size
            if size <= 0 or size > 15 * 1024 * 1024:
                return "", ""
            input_stream = stream.get_input_stream_at(0)
            reader = DataReader(input_stream)
            actual_size = await reader.load_async(size)
            if actual_size <= 0:
                return "", ""
            buf = bytearray(actual_size)
            reader.read_bytes(buf)

            digest = hashlib.sha1(buf).hexdigest()[:12]
            if digest == self._cached_thumbnail_hash and self._cached_thumbnail_b64:
                return self._cached_thumbnail_b64, digest

            # Detect actual image format from magic bytes or stream metadata
            mime = "image/jpeg"
            if buf.startswith(b"\x89PNG\r\n\x1a\n"):
                mime = "image/png"
            elif buf.startswith(b"RIFF") and len(buf) > 12 and buf[8:12] == b"WEBP":
                mime = "image/webp"
            elif buf.startswith(b"\xff\xd8\xff"):
                mime = "image/jpeg"
            elif buf.startswith(b"GIF8"):
                mime = "image/gif"
            elif hasattr(stream, "content_type") and stream.content_type:
                mime = stream.content_type

            b64_str = base64.b64encode(buf).decode('ascii')
            return f"data:{mime};base64,{b64_str}", digest
        except Exception:
            return "", ""
        finally:
            if reader:
                try:
                    reader.close()
                except Exception:
                    pass
            if stream:
                try:
                    stream.close()
                except Exception:
                    pass

    async def _select_best_session(self, manager):
        """
        Evaluates active media sessions and returns (session, props, playback_info, timeline)
        so callers reuse WinRT IPC results without redundant round-trips.
        """
        if not manager:
            return None, None, None, None
        try:
            sessions = manager.get_sessions()
        except Exception:
            return None, None, None, None
        if not sessions:
            return None, None, None, None

        current_session = None
        current_app_id = ""
        try:
            current_session = manager.get_current_session()
            if current_session is not None:
                current_app_id = getattr(current_session, "source_app_user_model_id", "") or ""
        except Exception:
            pass

        best_tuple = (None, None, None, None)
        best_score = -1

        for s in sessions:
            try:
                score = 0
                pb = s.get_playback_info()
                status = pb.playback_status if pb else None

                # Skip completely closed or stopped sessions to eliminate redundant IPC latency
                if status in (PlaybackStatus.CLOSED, PlaybackStatus.STOPPED):
                    continue

                if status == PlaybackStatus.PLAYING:
                    score += 100
                elif status == PlaybackStatus.CHANGING:
                    score += 40
                elif status == PlaybackStatus.PAUSED:
                    score += 20

                # OS-designated current session priority bonus (handles WinRT proxy equality safely)
                s_app_id = getattr(s, "source_app_user_model_id", "") or ""
                if current_session is not None and (s == current_session or (current_app_id and s_app_id == current_app_id)):
                    score += 25

                # Inspect properties for actual media presence
                props = await s.try_get_media_properties_async()
                if props:
                    title = (props.title or "").strip()
                    artist = (props.artist or props.album_artist or "").strip()
                    if title:
                        score += 50
                    if artist:
                        score += 20
                    if props.thumbnail:
                        score += 35

                tl = s.get_timeline_properties()
                if tl and tl.last_updated_time:
                    score += 5

                if score > best_score:
                    best_score = score
                    best_tuple = (s, props, pb, tl)
            except Exception:
                continue

        if best_tuple[0] is not None:
            return best_tuple

        fallback = current_session or (sessions[0] if len(sessions) > 0 else None)
        if fallback is None:
            return None, None, None, None
        try:
            props = await fallback.try_get_media_properties_async()
            pb = fallback.get_playback_info()
            tl = fallback.get_timeline_properties()
            return fallback, props, pb, tl
        except Exception:
            return fallback, None, None, None

    async def get_current_media_info(self):
        try:
            if not _ensure_winsdk():
                return None
            if self._media_manager is None:
                self._media_manager = await MediaManager.request_async()
            manager = self._media_manager
            if not manager:
                return None

            target_session, properties, playback_info, timeline = await self._select_best_session(manager)

            if not target_session:
                self._cached_track_key = None
                self._cached_thumbnail_b64 = ""
                self._cached_thumbnail_hash = ""
                self._prev_track_thumb_hash = ""
                self._transition_thumb_updated = False
                self._active_session_app = None
                return {
                    "title": "",
                    "artist": "",
                    "album": "",
                    "status": "Stopped",
                    "is_playing": False,
                    "thumbnail": "",
                    "position": 0,
                    "duration": 0,
                    "has_media": False,
                    "updated_at": time.time()
                }

            # Detect session source app change to avoid cross-app thumbnail retention
            app_id = getattr(target_session, "source_app_user_model_id", "") or ""
            if app_id != self._active_session_app:
                self._active_session_app = app_id
                self._cached_track_key = None
                self._prev_track_thumb_hash = self._cached_thumbnail_hash
                self._cached_thumbnail_b64 = ""
                self._cached_thumbnail_hash = ""
                self._transition_thumb_updated = False
                self._track_change_time = time.time()

            status_str = "Stopped"
            is_playing = False
            if playback_info:
                st = playback_info.playback_status
                if st == PlaybackStatus.PLAYING:
                    status_str = "Playing"
                    is_playing = True
                elif st == PlaybackStatus.PAUSED:
                    status_str = "Paused"
                    is_playing = False
                elif st == PlaybackStatus.STOPPED:
                    status_str = "Stopped"
                    is_playing = False
                elif st == PlaybackStatus.CHANGING:
                    status_str = "Changing"

            raw_title = properties.title if properties and properties.title else ""
            raw_artist = properties.artist if properties and properties.artist else ""
            album = properties.album_title if properties and properties.album_title else ""

            if not raw_artist and properties and properties.album_artist:
                raw_artist = properties.album_artist

            # Clean and extract multiple singers & title (O(1) cached lookup)
            clean_title, clean_artist = parse_song_and_artist(raw_title, raw_artist)

            # Timeline info (current position & duration)
            pos = 0.0
            dur = 0.0
            if timeline:
                try:
                    if timeline.end_time:
                        dur = max(0.0, float(timeline.end_time.total_seconds()))
                    if timeline.position:
                        raw_pos = max(0.0, float(timeline.position.total_seconds()))
                        if is_playing and timeline.last_updated_time:
                            lut = timeline.last_updated_time
                            if lut.tzinfo is None:
                                lut = lut.replace(tzinfo=datetime.timezone.utc)
                            now_utc = datetime.datetime.now(datetime.timezone.utc)
                            delta = (now_utc - lut).total_seconds()
                            if 0.0 <= delta < 3600.0:
                                raw_pos += delta
                        if dur > 0:
                            pos = min(dur, raw_pos)
                        else:
                            pos = raw_pos
                except Exception:
                    pass

            # Anti-jitter: prevent micro-backwards timestamp jumping during normal playback
            song_key = f"{clean_title}::{clean_artist}"
            if song_key == self._last_smooth_song and is_playing:
                if 0.0 < (self._last_smooth_pos - pos) < 2.0:
                    pos = self._last_smooth_pos
                else:
                    self._last_smooth_pos = pos
            else:
                self._last_smooth_song = song_key
                self._last_smooth_pos = pos

            # Thumbnail: smart update during transition window until art changes, plus low-frequency 15s check
            now = time.time()
            track_key = (clean_title, clean_artist, album)
            if track_key != self._cached_track_key:
                self._cached_track_key = track_key
                self._prev_track_thumb_hash = self._cached_thumbnail_hash
                self._cached_thumbnail_b64 = ""
                self._cached_thumbnail_hash = ""
                self._transition_thumb_updated = False
                self._track_change_time = now

            in_transition = (now - self._track_change_time <= 4.0) and (not self._transition_thumb_updated)
            periodic_check = (now - self._last_thumb_periodic_check >= 15.0)

            if (not self._cached_thumbnail_b64) or in_transition or periodic_check:
                self._last_thumb_periodic_check = now
                if properties and properties.thumbnail:
                    new_thumb, new_hash = await self._extract_thumbnail(properties.thumbnail)
                    if new_thumb:
                        self._cached_thumbnail_b64 = new_thumb
                        self._cached_thumbnail_hash = new_hash
                        if new_hash and new_hash != self._prev_track_thumb_hash:
                            self._transition_thumb_updated = True

            thumbnail_b64 = self._cached_thumbnail_b64
            has_media = bool(clean_title or clean_artist)

            return {
                "title": clean_title,
                "artist": clean_artist,
                "album": album,
                "status": status_str,
                "is_playing": is_playing,
                "thumbnail": thumbnail_b64,
                "position": pos,
                "duration": dur,
                "has_media": has_media,
                "updated_at": time.time()
            }
        except Exception as e:
            logger.debug(f"Media info extraction exception: {e}")
            self._media_manager = None
            return None

    async def start_monitoring(self, poll_interval=0.5):
        self.is_running = True
        while self.is_running:
            try:
                info = await self.get_current_media_info()
                if info is not None:
                    now = time.time()
                    with self._data_lock:
                        cur = self.current_data
                        meta_changed = (
                            info["title"] != cur["title"] or
                            info["artist"] != cur["artist"] or
                            info["status"] != cur["status"] or
                            info["has_media"] != cur["has_media"] or
                            info["thumbnail"] != cur.get("thumbnail", "") or
                            abs(info["duration"] - cur.get("duration", 0)) > 2
                        )
                        time_jump = abs(info["position"] - cur.get("position", 0)) > 2.0
                        periodic_sync = (now - self._last_broadcast_time >= 3.0)

                        if meta_changed or time_jump or periodic_sync:
                            info["active_theme"] = self.active_theme
                            self.current_data = info
                            self._last_broadcast_time = now
                            # Omit unchanged base64 thumbnail on pure time-sync ticks (~99% smaller WS frame)
                            if meta_changed:
                                broadcast_payload = dict(info)
                            else:
                                broadcast_payload = dict(info)
                                broadcast_payload["thumbnail"] = ""
                                broadcast_payload["thumbnail_unchanged"] = True
                        else:
                            cur["position"] = info["position"]
                            cur["duration"] = info["duration"]
                            cur["updated_at"] = info["updated_at"]
                            broadcast_payload = None

                    if broadcast_payload is not None and self.on_update_callback:
                        if asyncio.iscoroutinefunction(self.on_update_callback):
                            await self.on_update_callback(broadcast_payload)
                        else:
                            self.on_update_callback(broadcast_payload)

            except Exception as e:
                logger.debug(f"Media monitor tick exception: {e}")

            await asyncio.sleep(poll_interval)

    def stop_monitoring(self):
        self.is_running = False
