from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import yt_dlp

logger = logging.getLogger(__name__)

MAX_TELEGRAM_BYTES = 49 * 1024 * 1024  # Telegram Bot API 50 MB upload cap
MAX_DURATION_SECONDS = 45 * 60
_YOUTUBE_URL_RE = re.compile(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", re.IGNORECASE)


class MusicServiceError(Exception):
    """User-facing error raised by MusicService."""

    def __init__(self, user_message: str, technical: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.technical = technical or user_message


@dataclass(frozen=True)
class YouTubeTrack:
    video_id: str
    title: str
    channel: str
    duration_sec: int | None
    duration_text: str
    url: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "video_id": self.video_id,
            "title": self.title,
            "channel": self.channel,
            "duration_sec": self.duration_sec,
            "duration_text": self.duration_text,
            "url": self.url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> YouTubeTrack:
        return cls(
            video_id=str(data["video_id"]),
            title=str(data["title"]),
            channel=str(data.get("channel") or "YouTube"),
            duration_sec=int(data["duration_sec"]) if data.get("duration_sec") is not None else None,
            duration_text=str(data.get("duration_text") or "—"),
            url=str(data["url"]),
        )


@dataclass
class DownloadedMedia:
    file_path: Path
    temp_dir: Path
    title: str
    duration: int | None
    width: int | None = None
    height: int | None = None

    def cleanup(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)


def format_duration(seconds: int | float | None) -> str:
    """Format seconds as MM:SS or H:MM:SS."""
    if seconds is None or seconds < 0:
        return "—"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


class MusicService:
    """Searches YouTube and downloads clips as MP4 video or OGG/Opus voice messages."""

    def __init__(self) -> None:
        self._ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    async def search(self, query: str, limit: int = 8) -> list[YouTubeTrack]:
        cleaned = query.strip()
        if not cleaned:
            return []
        return await asyncio.to_thread(self._search_sync, cleaned, limit)

    def _search_sync(self, query: str, limit: int) -> list[YouTubeTrack]:
        is_url = bool(_YOUTUBE_URL_RE.match(query))
        target = query if is_url else f"ytsearch{limit}:{query}"
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": not is_url,
            "skip_download": True,
            "noplaylist": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target, download=False)
        except Exception as exc:
            logger.warning("YouTube search failed for %r: %s", query, exc)
            raise MusicServiceError(
                "YouTube'dan qidirishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
                technical=str(exc),
            ) from exc

        if not info:
            return []

        raw_entries = info.get("entries") if "entries" in info else [info]
        tracks: list[YouTubeTrack] = []
        for entry in raw_entries or []:
            if not entry or entry.get("is_live"):
                continue
            vid = entry.get("id")
            title = entry.get("title")
            if not vid or not title:
                continue
            dur_raw = entry.get("duration")
            dur_sec = int(dur_raw) if isinstance(dur_raw, (int, float)) else None
            channel = str(entry.get("channel") or entry.get("uploader") or "YouTube")
            url = str(entry.get("webpage_url") or entry.get("url") or f"https://www.youtube.com/watch?v={vid}")
            if not url.startswith("http"):
                url = f"https://www.youtube.com/watch?v={vid}"
            tracks.append(
                YouTubeTrack(
                    video_id=str(vid),
                    title=str(title),
                    channel=channel,
                    duration_sec=dur_sec,
                    duration_text=format_duration(dur_sec),
                    url=url,
                )
            )
            if len(tracks) >= limit:
                break
        return tracks

    async def download_video(self, url_or_id: str) -> DownloadedMedia:
        return await asyncio.to_thread(self._download_video_sync, url_or_id)

    async def download_voice(self, url_or_id: str) -> DownloadedMedia:
        return await asyncio.to_thread(self._download_voice_sync, url_or_id)

    @staticmethod
    def _normalize_url(url_or_id: str) -> str:
        return url_or_id if url_or_id.startswith("http") else f"https://www.youtube.com/watch?v={url_or_id}"

    def _download_video_sync(self, url_or_id: str) -> DownloadedMedia:
        url = self._normalize_url(url_or_id)
        temp_dir = Path(tempfile.mkdtemp(prefix="ytvid_"))
        try:
            opts: dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "ffmpeg_location": self._ffmpeg_exe,
                "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
                "format": (
                    "bestvideo[ext=mp4][height<=720][filesize<?42M]+bestaudio[ext=m4a][filesize<?15M]/"
                    "bestvideo[height<=480][filesize<?42M]+bestaudio[filesize<?15M]/"
                    "best[ext=mp4][height<=720][filesize<?48M]/"
                    "best[ext=mp4]/best"
                ),
                "merge_output_format": "mp4",
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    raise MusicServiceError("Video ma'lumotlari topilmadi.")
                if info.get("is_live"):
                    raise MusicServiceError("Jonli efir (Live) videolarni yuklab bo'lmaydi.")
                dur = info.get("duration")
                if isinstance(dur, (int, float)) and dur > MAX_DURATION_SECONDS:
                    raise MusicServiceError("Video juda uzun (45 daqiqadan katta).")
                info = ydl.extract_info(url, download=True)
                downloaded = Path(ydl.prepare_filename(info))
                mp4_candidate = downloaded.with_suffix(".mp4")
                final_file = mp4_candidate if mp4_candidate.exists() else downloaded

            if not final_file.exists():
                files = [p for p in temp_dir.iterdir() if p.is_file()]
                if not files:
                    raise MusicServiceError("Video faylini yuklab bo'lmadi.")
                final_file = files[0]

            if final_file.stat().st_size > MAX_TELEGRAM_BYTES:
                raise MusicServiceError(
                    "Video hajmi Telegram limiti (50 MB) dan katta. Uni 🎙 Golosovoy shaklida yuklab ko'ring."
                )

            return DownloadedMedia(
                file_path=final_file,
                temp_dir=temp_dir,
                title=str(info.get("title") or "Video"),
                duration=int(info["duration"]) if isinstance(info.get("duration"), (int, float)) else None,
                width=int(info["width"]) if isinstance(info.get("width"), (int, float)) else None,
                height=int(info["height"]) if isinstance(info.get("height"), (int, float)) else None,
            )
        except MusicServiceError:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(temp_dir, ignore_errors=True)
            logger.warning("Video download failed for %s: %s", url, exc)
            raise MusicServiceError(
                "Videoni yuklab bo'lmadi. Boshqa natijani yoki golosovoy formatni tanlab ko'ring.",
                technical=str(exc),
            ) from exc

    def _download_voice_sync(self, url_or_id: str) -> DownloadedMedia:
        url = self._normalize_url(url_or_id)
        temp_dir = Path(tempfile.mkdtemp(prefix="ytvoice_"))
        try:
            opts: dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "ffmpeg_location": self._ffmpeg_exe,
                "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
                "format": "bestaudio[filesize<48M]/bestaudio/best",
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    raise MusicServiceError("Audio ma'lumotlari topilmadi.")
                if info.get("is_live"):
                    raise MusicServiceError("Jonli efir (Live) audioni yuklab bo'lmaydi.")
                dur = info.get("duration")
                if isinstance(dur, (int, float)) and dur > MAX_DURATION_SECONDS:
                    raise MusicServiceError("Audio juda uzun (45 daqiqadan katta).")
                info = ydl.extract_info(url, download=True)
                src_file = Path(ydl.prepare_filename(info))

            if not src_file.exists():
                files = [p for p in temp_dir.iterdir() if p.is_file()]
                if not files:
                    raise MusicServiceError("Audio faylini yuklab bo'lmadi.")
                src_file = files[0]

            ogg_file = temp_dir / f"{src_file.stem}.ogg"
            cmd = [
                self._ffmpeg_exe,
                "-y",
                "-i",
                str(src_file),
                "-vn",
                "-c:a",
                "libopus",
                "-b:a",
                "64k",
                "-vbr",
                "on",
                "-ac",
                "1",
                str(ogg_file),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if proc.returncode != 0 or not ogg_file.exists():
                raise MusicServiceError(
                    "Audioni ovozli xabar (golosovoy) formatiga o'girishda xatolik yuz berdi.",
                    technical=proc.stderr[-400:],
                )

            if ogg_file.stat().st_size > MAX_TELEGRAM_BYTES:
                raise MusicServiceError("Ovozli xabar hajmi Telegram limiti (50 MB) dan oshib ketdi.")

            return DownloadedMedia(
                file_path=ogg_file,
                temp_dir=temp_dir,
                title=str(info.get("title") or "Musiqa"),
                duration=int(info["duration"]) if isinstance(info.get("duration"), (int, float)) else None,
            )
        except MusicServiceError:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(temp_dir, ignore_errors=True)
            logger.warning("Voice download failed for %s: %s", url, exc)
            raise MusicServiceError(
                "Musiqani ovozli xabar shaklida yuklab bo'lmadi.",
                technical=str(exc),
            ) from exc
