import os
import re
import asyncio
import logging
import subprocess
from typing import List, Tuple, Optional, Any
import edge_tts
from mutagen.mp3 import MP3

logger = logging.getLogger(__name__)

DEFAULT_VOICE = "en-US-AndrewNeural"
DEFAULT_SPEED = 1.25

SERIOUS_WORDS = {
    "delay", "delayed", "rogue", "sabotage", "risk", "risks", "attack",
    "danger", "warning", "concern", "claims", "pushback", "problem",
    "threat", "fail", "failure", "vulnerability", "exploit", "careful"
}

EXCITED_WORDS = {
    "breaking", "stop", "wait", "massive", "huge", "twist", "shocking",
    "2027", "faster", "first", "revealed", "surge", "breakthrough"
}


def _split_narration_phrases(text: str) -> List[str]:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return ["Next slide."]
    phrases = [p.strip() for p in re.split(r"(?<=[.!?])\s+", clean) if p.strip()]
    return phrases if phrases else [clean]


def _choose_prosody(
    phrase: str,
    idx: int,
    slide_tone: Optional[str] = None,
    base_speed: float = DEFAULT_SPEED
) -> Tuple[str, str]:
    """
    Returns (rate, pitch) for edge-tts anchored around base_speed (e.g. 1.25x -> +25%)
    so narration stays brisk while shifting naturally between high hooks and lower emphasis.
    """
    lower = phrase.lower()
    words = set(re.findall(r"[a-z0-9]+", lower))
    base_pct = int(round((base_speed - 1.0) * 100))

    def _fmt_rate(delta: int) -> str:
        val = max(-50, min(100, base_pct + delta))
        return f"{val:+d}%"

    if "?" in phrase:
        return _fmt_rate(7), "+8Hz"
    if "!" in phrase or (words & EXCITED_WORDS and idx == 0):
        return _fmt_rate(10), "+9Hz"
    if words & SERIOUS_WORDS:
        return _fmt_rate(-4), "-6Hz"

    if slide_tone == "excited":
        return (_fmt_rate(9), "+7Hz") if idx % 2 == 0 else (_fmt_rate(4), "+2Hz")
    if slide_tone == "serious":
        return (_fmt_rate(-3), "-5Hz") if idx % 2 == 0 else (_fmt_rate(1), "-1Hz")
    if slide_tone == "curious":
        return (_fmt_rate(6), "+6Hz") if idx % 2 == 0 else (_fmt_rate(2), "+1Hz")

    # Natural conversational wave (alternates pitch gently instead of flat reading)
    return (_fmt_rate(6), "+5Hz") if idx % 2 == 0 else (_fmt_rate(1), "-3Hz")


def _format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs = ms_total // 3600000
    mins = (ms_total % 3600000) // 60000
    secs = (ms_total % 60000) // 1000
    ms = ms_total % 1000
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


async def _synthesize_phrase(
    phrase: str,
    out_mp3: str,
    voice: str,
    rate: str,
    pitch: str
) -> float:
    communicate = edge_tts.Communicate(phrase, voice, rate=rate, pitch=pitch)
    with open(out_mp3, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
    info = MP3(out_mp3)
    return float(info.info.length)


async def _generate_expressive_slide_audio(
    text: str,
    output_audio_path: str,
    output_srt_path: str,
    voice: str = DEFAULT_VOICE,
    slide_tone: Optional[str] = None,
    base_speed: float = DEFAULT_SPEED,
    buffer_seconds: float = 0.25
) -> float:
    phrases = _split_narration_phrases(text)
    temp_dir = os.path.dirname(output_audio_path)
    base_name = os.path.splitext(os.path.basename(output_audio_path))[0]

    part_files: List[str] = []
    srt_entries: List[str] = []
    cursor_sec = 0.0

    try:
        for idx, phrase in enumerate(phrases):
            rate, pitch = _choose_prosody(phrase, idx, slide_tone=slide_tone, base_speed=base_speed)
            part_mp3 = os.path.join(temp_dir, f"{base_name}_p{idx}.mp3")
            dur = await _synthesize_phrase(phrase, part_mp3, voice=voice, rate=rate, pitch=pitch)
            part_files.append(part_mp3)

            start_ts = _format_srt_ts(cursor_sec)
            end_ts = _format_srt_ts(cursor_sec + dur)
            srt_entries.append(f"{idx + 1}\n{start_ts} --> {end_ts}\n{phrase}\n")
            cursor_sec += dur

        if len(part_files) == 1:
            os.replace(part_files[0], output_audio_path)
        else:
            concat_txt = os.path.join(temp_dir, f"{base_name}_parts.txt")
            with open(concat_txt, "w", encoding="utf-8") as cf:
                for pf in part_files:
                    safe_pf = os.path.abspath(pf).replace("\\", "/")
                    cf.write(f"file '{safe_pf}'\n")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_txt, "-c:a", "libmp3lame", "-b:a", "192k",
                    output_audio_path
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True
            )
            if os.path.exists(concat_txt):
                os.remove(concat_txt)
            for pf in part_files:
                if os.path.exists(pf):
                    os.remove(pf)

        with open(output_srt_path, "w", encoding="utf-8") as sf:
            sf.write("\n".join(srt_entries))

        actual_duration = float(MP3(output_audio_path).info.length)
        return actual_duration + buffer_seconds
    except Exception:
        for pf in part_files:
            if os.path.exists(pf):
                try:
                    os.remove(pf)
                except OSError:
                    pass
        raise


def _generate_silent_audio_fallback(
    text: str,
    output_audio_path: str,
    output_srt_path: str,
    duration_per_word: float = 0.28,
    buffer_seconds: float = 0.25
) -> float:
    """Offline fallback if edge-tts fails or is blocked."""
    words = len(text.split())
    duration = max(3.0, (words * duration_per_word) + buffer_seconds)

    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
        "-t", f"{duration:.2f}",
        "-c:a", "libmp3lame", "-b:a", "128k", output_audio_path
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write(f"1\n00:00:00,000 --> {_format_srt_ts(duration)}\n{text}\n\n")

    return duration


def can_reach_tts_service(timeout: float = 1.2) -> bool:
    import socket
    try:
        sock = socket.create_connection(("speech.platform.bing.com", 443), timeout=timeout)
        sock.close()
        return True
    except OSError:
        return False


def generate_tts_for_slides(
    slides: List[Any],
    output_dir: str,
    voice: str = DEFAULT_VOICE,
    base_speed: float = DEFAULT_SPEED,
    buffer_seconds: float = 0.25
) -> List[Tuple[str, str, float]]:
    os.makedirs(output_dir, exist_ok=True)
    results = []
    online = can_reach_tts_service()
    if not online:
        logger.info("Speech service endpoint not reachable (offline/sandbox). Using rapid audio synthesis fallback.")

    for idx, slide in enumerate(slides, 1):
        audio_path = os.path.join(output_dir, f"slide_{idx}.mp3")
        srt_path = os.path.join(output_dir, f"slide_{idx}.srt")
        narration = getattr(slide, "narration_text", "") or "Next slide."
        slide_tone = getattr(slide, "voice_tone", None)

        if online:
            last_err = None
            for attempt in range(2):
                try:
                    duration = asyncio.run(asyncio.wait_for(_generate_expressive_slide_audio(
                        text=narration,
                        output_audio_path=audio_path,
                        output_srt_path=srt_path,
                        voice=voice,
                        slide_tone=slide_tone,
                        base_speed=base_speed,
                        buffer_seconds=buffer_seconds
                    ), timeout=35.0))
                    logger.info(f"Generated expressive TTS for slide {idx} (tone={slide_tone or 'wave'}, speed={base_speed}x): {duration:.2f}s")
                    last_err = None
                    break
                except Exception as e:
                    last_err = e
            if last_err is not None:
                logger.warning(f"edge-tts failed for slide {idx} ({last_err}). Generating fallback audio.")
                duration = _generate_silent_audio_fallback(
                    text=narration,
                    output_audio_path=audio_path,
                    output_srt_path=srt_path,
                    buffer_seconds=buffer_seconds
                )
        else:
            duration = _generate_silent_audio_fallback(
                text=narration,
                output_audio_path=audio_path,
                output_srt_path=srt_path,
                buffer_seconds=buffer_seconds
            )

        results.append((audio_path, srt_path, duration))

    return results
