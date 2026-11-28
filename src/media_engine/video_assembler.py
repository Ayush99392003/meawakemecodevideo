import os
import subprocess
import logging
from typing import List, Tuple, Optional

logger = logging.getLogger(__name__)


def escape_ffmpeg_path(path: str) -> str:
    """Escapes file paths for ffmpeg filter arguments on Windows."""
    # Convert backslashes to forward slashes and escape colons
    return os.path.abspath(path).replace("\\", "/").replace(":", "\\:")


def create_slide_clip(
    image_path: str,
    audio_path: str,
    srt_path: str,
    duration: float,
    output_clip_path: str,
    aspect_ratio: str = "9:16",
    burn_captions: bool = False
) -> bool:
    width, height = (1080, 1920) if aspect_ratio == "9:16" else (1920, 1080)
    total_frames = max(30, int(duration * 30))

    # Ken Burns subtle zoom
    zoom_filter = f"zoompan=z='min(zoom+0.0005,1.06)':d={total_frames}:s={width}x{height}:fps=30"

    if burn_captions and os.path.exists(srt_path) and os.path.getsize(srt_path) > 0:
        escaped_srt = escape_ffmpeg_path(srt_path)
        font_size = "16" if aspect_ratio == "9:16" else "22"
        margin_v = "65" if aspect_ratio == "9:16" else "24"
        subtitle_style = f"subtitles='{escaped_srt}':force_style='FontSize={font_size},PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=2,Shadow=1,MarginV={margin_v},Alignment=2'"
        filter_complex = f"{zoom_filter},{subtitle_style}"
    else:
        filter_complex = zoom_filter

    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", image_path,
        "-i", audio_path,
        "-vf", filter_complex,
        "-c:v", "libx264",
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", f"{duration:.3f}",
        output_clip_path
    ]

    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
        return True
    except subprocess.CalledProcessError as e:
        logger.warning(f"FFmpeg with subtitles filter failed, falling back without burned subtitles: {e.stderr.decode('utf-8', errors='ignore')[:300]}")
        # Fallback without subtitle filter if libass/subtitles filter has pathing issues
        cmd_fallback = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", image_path,
            "-i", audio_path,
            "-vf", zoom_filter,
            "-c:v", "libx264",
            "-preset", "fast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-t", f"{duration:.3f}",
            output_clip_path
        ]
        try:
            subprocess.run(cmd_fallback, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            return True
        except Exception as e2:
            logger.error(f"Failed to create clip for {image_path}: {e2}")
            return False


def assemble_final_video(
    clip_paths: List[str],
    output_video_path: str,
    bg_music_path: Optional[str] = None
) -> bool:
    os.makedirs(os.path.dirname(output_video_path), exist_ok=True)
    temp_dir = os.path.dirname(output_video_path)
    concat_list_file = os.path.join(temp_dir, "concat_clips.txt")

    # Write concat manifest using absolute paths so FFmpeg resolves them regardless of manifest location
    with open(concat_list_file, "w", encoding="utf-8") as f:
        for clip in clip_paths:
            safe_clip = os.path.abspath(clip).replace("\\", "/")
            f.write(f"file '{safe_clip}'\n")

    unmixed_path = os.path.join(temp_dir, "temp_concat_unmixed.mp4")

    # Step 1: Concat clips
    concat_cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", concat_list_file,
        "-c", "copy",
        unmixed_path
    ]

    try:
        subprocess.run(concat_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except Exception as e:
        logger.error(f"FFmpeg concat failed: {e}")
        return False
    finally:
        if os.path.exists(concat_list_file):
            try:
                os.remove(concat_list_file)
            except OSError:
                pass

    # Step 2: Mix background audio if provided
    if bg_music_path and os.path.exists(bg_music_path):
        mix_cmd = [
            "ffmpeg", "-y",
            "-i", unmixed_path,
            "-stream_loop", "-1", "-i", bg_music_path,
            "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:weights=1 0.08[a]",
            "-map", "0:v",
            "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "192k",
            output_video_path
        ]
        try:
            subprocess.run(mix_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if os.path.exists(unmixed_path):
                os.remove(unmixed_path)
            return True
        except Exception as e:
            logger.warning(f"Background music mix failed ({e}). Using unmixed video.")

    # If no music or mix failed, copy to output
    if os.path.exists(unmixed_path):
        if os.path.exists(output_video_path):
            os.remove(output_video_path)
        os.rename(unmixed_path, output_video_path)
        return True

    return False
