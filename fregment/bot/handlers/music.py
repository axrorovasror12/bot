from __future__ import annotations

import asyncio
import html
import logging
from typing import Any

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from bot.keyboards import back_to_menu_kb, cancel_kb
from bot.services import DownloadedMedia, MusicService, MusicServiceError, YouTubeTrack
from bot.states import MusicState

logger = logging.getLogger(__name__)
router = Router(name="music")
entry_router = Router(name="music_entry")
fallback_router = Router(name="music_fallback")
_active_downloads: set[tuple[int, str]] = set()

_SEARCH_PROMPT = (
    "🎵 <b>YouTube Musiqa & Klip qidiruvi</b>\n\n"
    "Qaysi qo'shiqni qidiryapsiz?\n"
    "<b>Qo'shiq nomini</b> yoki <b>qo'shiqchining ism-familiyasini</b> yozing\n"
    "<i>(masalan: <code>Konsta - Havo</code> yoki <code>Sherali Jo'rayev</code>)</i>:"
)


def _truncate_label(title: str, duration: str, max_len: int = 52, prefix: str = "🎵 ") -> str:
    suffix = f" ({duration})"
    avail = max(12, max_len - len(prefix) - len(suffix))
    clean = " ".join(title.split())
    if len(clean) > avail:
        clean = clean[: avail - 1].rstrip() + "…"
    return f"{prefix}{clean}{suffix}"


@entry_router.message(F.text == "🎵 Musiqa (YouTube)")
async def msg_music_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(MusicState.entering_query)
    await message.answer(_SEARCH_PROMPT, reply_markup=cancel_kb())


@router.callback_query(F.data == "music:search")
async def cb_music_search(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if callback.message is None:
        return
    await state.set_state(MusicState.entering_query)
    await callback.message.answer(_SEARCH_PROMPT, reply_markup=cancel_kb())


@router.message(MusicState.entering_query)
@fallback_router.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def msg_music_query(
    message: Message,
    state: FSMContext,
    music_service: MusicService,
) -> None:
    query = (message.text or "").strip()
    if not query or len(query) < 2:
        await message.answer("❌ Qo'shiq nomi yoki qo'shiqchi ism-familiyasini kiriting (kamida 2 ta belgi).")
        return

    wait_msg = await message.answer("🔍 YouTube'dan qidirilmoqda...")
    try:
        tracks = await music_service.search(query, limit=1)
    except MusicServiceError as exc:
        await wait_msg.edit_text(f"❌ {html.escape(exc.user_message)}", reply_markup=back_to_menu_kb())
        return

    if not tracks:
        await wait_msg.edit_text(
            "😕 Hech narsa topilmadi. Boshqa qo'shiq nomi yoki ijrochini yozib ko'ring.",
            reply_markup=cancel_kb(),
        )
        return

    await state.set_state(None)
    track = tracks[0]
    user_id = message.from_user.id if message.from_user else message.chat.id
    await _deliver_voice_and_clip(
        target_msg=message,
        status_msg=wait_msg,
        user_id=user_id,
        track=track,
        music_service=music_service,
    )


@router.callback_query(F.data.startswith("music:vid:"))
async def cb_music_pick_by_id(
    callback: CallbackQuery,
    state: FSMContext,
    music_service: MusicService,
) -> None:
    if callback.message is None or callback.data is None:
        return
    video_id = callback.data.split(":", 2)[-1]
    data = await state.get_data()
    track_map: dict[str, dict[str, Any]] = data.get("music_track_map") or {}
    raw_track = track_map.get(video_id)
    track = (
        YouTubeTrack.from_dict(raw_track)
        if raw_track
        else YouTubeTrack(
            video_id=video_id,
            title="YouTube qo'shiq",
            channel="YouTube",
            duration_sec=None,
            duration_text="—",
            url=f"https://www.youtube.com/watch?v={video_id}",
        )
    )
    await callback.answer("Yuklanmoqda...")
    status_msg = await callback.message.answer("⏳ Yuklanmoqda...")
    await _deliver_voice_and_clip(
        target_msg=callback.message,
        status_msg=status_msg,
        user_id=callback.from_user.id,
        track=track,
        music_service=music_service,
    )


async def _deliver_voice_and_clip(
    *,
    target_msg: Message,
    status_msg: Any,
    user_id: int,
    track: YouTubeTrack,
    music_service: MusicService,
) -> None:
    dl_key = (user_id, track.video_id)
    if dl_key in _active_downloads:
        await status_msg.edit_text("⏳ Bu qo'shiq hozir yuklanmoqda, biroz kuting...")
        return

    _active_downloads.add(dl_key)
    await status_msg.edit_text(
        f"⏳ <b>Topildi! Golosovoy va video klipi tayyorlanmoqda...</b>\n"
        f"🎵 <b>{html.escape(track.title)}</b>\n"
        f"👤 {html.escape(track.channel)} ({html.escape(track.duration_text)})"
    )

    voice_media: DownloadedMedia | None = None
    video_media: DownloadedMedia | None = None
    errors: list[str] = []

    try:
        try:
            await target_msg.bot.send_chat_action(target_msg.chat.id, ChatAction.RECORD_VOICE)
        except Exception:
            pass

        voice_res, video_res = await asyncio.gather(
            music_service.download_voice(track.url),
            music_service.download_video(track.url),
            return_exceptions=True,
        )

        if isinstance(voice_res, DownloadedMedia):
            voice_media = voice_res
            try:
                await target_msg.answer_voice(
                    voice=FSInputFile(voice_media.file_path),
                    caption=f"🎙 <b>{html.escape(voice_media.title)}</b>\n👤 {html.escape(track.channel)}"[:1024],
                    duration=voice_media.duration,
                    request_timeout=180,
                )
            except Exception as exc:
                logger.warning("Failed sending voice for %s: %s", track.video_id, exc)
                errors.append("Golosovoyni Telegram'ga yuborib bo'lmadi.")
        elif isinstance(voice_res, MusicServiceError):
            errors.append(f"Golosovoy: {voice_res.user_message}")
        else:
            logger.warning("Voice download error for %s: %r", track.video_id, voice_res)
            errors.append("Golosovoyni yuklab bo'lmadi.")

        if isinstance(video_res, DownloadedMedia):
            video_media = video_res
            try:
                await target_msg.bot.send_chat_action(target_msg.chat.id, ChatAction.UPLOAD_VIDEO)
            except Exception:
                pass
            try:
                await target_msg.answer_video(
                    video=FSInputFile(video_media.file_path),
                    caption=f"🎬 <b>{html.escape(video_media.title)}</b>\n👤 {html.escape(track.channel)}"[:1024],
                    duration=video_media.duration,
                    width=video_media.width,
                    height=video_media.height,
                    supports_streaming=True,
                    request_timeout=180,
                )
            except Exception as exc:
                logger.warning("Failed sending video for %s: %s", track.video_id, exc)
                errors.append("Video klipni Telegram'ga yuborib bo'lmadi.")
        elif isinstance(video_res, MusicServiceError):
            errors.append(f"Video klip: {video_res.user_message}")
        else:
            logger.warning("Video download error for %s: %r", track.video_id, video_res)
            errors.append("Video klipni yuklab bo'lmadi.")

        if errors:
            await status_msg.edit_text("⚠️ " + "\n".join(html.escape(e) for e in errors))
        else:
            try:
                await status_msg.delete()
            except Exception:
                pass
    finally:
        if voice_media is not None:
            voice_media.cleanup()
        if video_media is not None:
            video_media.cleanup()
        _active_downloads.discard(dl_key)
