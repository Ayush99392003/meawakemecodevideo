import os
import urllib.parse
import logging
from typing import Optional
import requests
from PIL import Image, ImageDraw

from src.media_engine.stickman_animator import FontPack, _wrap_text, _blend

logger = logging.getLogger(__name__)


def download_pollinations_art(prompt: str, output_path: str, api_key: Optional[str] = None) -> bool:
    encoded_prompt = urllib.parse.quote(prompt.strip())
    url = f"https://gen.pollinations.ai/image/{encoded_prompt}?model=flux&width=1280&height=720"
    if api_key:
        url += f"&key={api_key}"

    try:
        logger.info(f"Fetching background art from Pollinations: {prompt[:50]}...")
        resp = requests.get(url, timeout=4.0, headers={"User-Agent": "AutonomousYouTubeAgent/1.0"})
        if resp.status_code == 200 and len(resp.content) > 5000:
            with open(output_path, "wb") as f:
                f.write(resp.content)
            logger.info(f"Saved background art to {output_path}")
            return True
        logger.warning(f"Pollinations returned status {resp.status_code}")
    except Exception as e:
        logger.warning(f"Failed to fetch Pollinations art ({e}). Using procedural dark tech background.")
    return False


def _render_thumbnail_pillow(
    headline: str,
    bg_image_path: Optional[str],
    output_path: str
) -> str:
    """Fast, deterministic 1280x720 thumbnail compositor using Pillow."""
    fonts = FontPack(scale=1.2)
    base_color = (9, 13, 22)
    accent = (56, 189, 248)

    if bg_image_path and os.path.exists(bg_image_path):
        try:
            bg = Image.open(bg_image_path).convert("RGBA").resize((1280, 720))
            overlay = Image.new("RGBA", (1280, 720), (9, 13, 22, 165))
            img = Image.alpha_composite(bg, overlay).convert("RGB")
        except Exception:
            img = Image.new("RGB", (1280, 720), color=base_color)
    else:
        img = Image.new("RGB", (1280, 720), color=base_color)

    draw = ImageDraw.Draw(img)

    if not bg_image_path or not os.path.exists(bg_image_path):
        # Ambient glow + grid
        for step in range(6, 0, -1):
            rad = int(420 * (step / 6.0))
            c = _blend(base_color, accent, 0.14 * (1.0 - step / 7.0))
            draw.ellipse([960 - rad, 340 - rad, 960 + rad, 340 + rad], fill=c)
        for gx in range(0, 1280, 64):
            draw.line([(gx, 0), (gx, 720)], fill=(18, 26, 42), width=1)
        for gy in range(0, 720, 64):
            draw.line([(0, gy), (1280, gy)], fill=(18, 26, 42), width=1)

    # Outer tech frame & badge
    draw.rounded_rectangle([42, 42, 1238, 678], radius=24, outline=accent, width=4)
    draw.rounded_rectangle([80, 80, 360, 138], radius=10, fill=(245, 158, 11))
    draw.text((104, 96), "BREAKING INTEL", font=fonts.mono, fill=(9, 13, 22))

    # Bold wrapped headline
    y = 220
    for line in _wrap_text(headline.upper(), fonts.h1, 1080, max_lines=3):
        draw.text((82, y + 4), line, font=fonts.h1, fill=(0, 0, 0))
        draw.text((80, y), line, font=fonts.h1, fill=(255, 255, 255))
        y += int(fonts.h1.size * 1.28)

    draw.rectangle([80, 540, 88, 600], fill=accent)
    draw.text((106, 554), "Architecture, Benchmarks & Stickman Breakdown", font=fonts.body, fill=(203, 213, 225))

    img.save(output_path, format="PNG")
    logger.info(f"Composited thumbnail saved to {output_path}")
    return output_path


def generate_thumbnail(
    headline: str,
    prompt: Optional[str],
    output_path: str,
    api_key: Optional[str] = None
) -> str:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    bg_art_path = os.path.join(os.path.dirname(output_path), "bg_art.jpg")

    pollinations_key = api_key or os.getenv("POLLINATIONS_API_KEY")
    art_prompt = prompt or f"futuristic cybernetic AI neural network server core glowing cyan, dark moody lighting: {headline}"

    art_downloaded = False
    if pollinations_key:
        art_downloaded = download_pollinations_art(art_prompt, bg_art_path, api_key=pollinations_key)

    chosen_bg = bg_art_path if art_downloaded else None
    return _render_thumbnail_pillow(headline, chosen_bg, output_path)
