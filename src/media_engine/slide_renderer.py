import os
import asyncio
import logging
from typing import List, Dict, Any, Optional
from jinja2 import Environment, FileSystemLoader
import jinja2

try:
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None

logger = logging.getLogger(__name__)

TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


def get_jinja_env() -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES_DIR),
        autoescape=jinja2.select_autoescape(["html", "xml"])
    )


async def _render_slides_playwright(
    slides: List[Any],
    aspect_ratio: str,
    output_dir: str
) -> List[str]:
    env = get_jinja_env()
    total_slides = len(slides)
    rendered_image_paths = []

    if aspect_ratio == "9:16":
        viewport = {"width": 1080, "height": 1920}
        base_template_name = "base_short.html"
    else:
        viewport = {"width": 1920, "height": 1080}
        base_template_name = "base_long.html"

    base_template = env.get_template(base_template_name)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-gpu"]
        )
        page = await browser.new_page(viewport=viewport)

        for idx, slide in enumerate(slides, 1):
            slide_dict = slide.model_dump() if hasattr(slide, "model_dump") else dict(slide)
            html_content = base_template.render(
                slide=slide_dict,
                total_slides=total_slides
            )

            output_img_path = os.path.join(output_dir, f"slide_{idx}.png")
            await page.set_content(html_content, wait_until="domcontentloaded")
            # Wait brief moment for layout/fonts to settle
            await page.wait_for_timeout(100)
            await page.screenshot(path=output_img_path, type="png")
            rendered_image_paths.append(output_img_path)
            logger.info(f"Rendered slide {idx}/{total_slides} -> {output_img_path}")

        await browser.close()

    return rendered_image_paths


def _render_slides_fallback(slides: List[Any], aspect_ratio: str, output_dir: str) -> List[str]:
    """Generates clean PNG slides using PIL if Playwright is unavailable."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = (1080, 1920) if aspect_ratio == "9:16" else (1920, 1080)
    total_slides = len(slides)
    rendered_paths = []

    for idx, slide in enumerate(slides, 1):
        img = Image.new("RGB", (width, height), color=(9, 13, 22))
        draw = ImageDraw.Draw(img)

        # Draw tech border
        draw.rectangle([40, 40, width - 40, height - 40], outline=(56, 189, 248), width=3)

        # Header info
        draw.text((80, 80), f"AI DISPATCH // SLIDE {idx}/{total_slides}", fill=(56, 189, 248))

        heading = getattr(slide, "heading", f"Slide {idx}")
        draw.text((80, 200), heading[:60], fill=(248, 250, 252))

        # Body points
        y = 350
        body_points = getattr(slide, "body_points", [])
        for pt in body_points:
            draw.text((100, y), f"• {pt}", fill=(203, 213, 225))
            y += 80

        # Progress bar
        fill_w = int((width - 160) * (idx / total_slides))
        draw.rectangle([80, height - 120, width - 80, height - 110], fill=(30, 41, 59))
        draw.rectangle([80, height - 120, 80 + fill_w, height - 110], fill=(56, 189, 248))

        out_path = os.path.join(output_dir, f"slide_{idx}.png")
        img.save(out_path)
        rendered_paths.append(out_path)

    return rendered_paths


def render_slides(slides: List[Any], aspect_ratio: str, output_dir: str) -> List[str]:
    os.makedirs(output_dir, exist_ok=True)
    if async_playwright:
        try:
            return asyncio.run(asyncio.wait_for(_render_slides_playwright(slides, aspect_ratio, output_dir), timeout=10.0))
        except Exception as e:
            logger.warning(f"Playwright slide rendering failed ({e}). Using image fallback.")
            return _render_slides_fallback(slides, aspect_ratio, output_dir)
    return _render_slides_fallback(slides, aspect_ratio, output_dir)
