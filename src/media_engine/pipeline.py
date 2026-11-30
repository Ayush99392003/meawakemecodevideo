import os
import shutil
import logging
import yaml
from typing import Optional
from src.media_engine.interface import MediaBlueprint, RenderResult, MediaEngineBase
from src.media_engine.tts_generator import generate_tts_for_slides, DEFAULT_VOICE, DEFAULT_SPEED
from src.media_engine.slide_renderer import render_slides
from src.media_engine.stickman_animator import render_animated_slide_clip
from src.media_engine.thumbnail_generator import generate_thumbnail
from src.media_engine.video_assembler import create_slide_clip, assemble_final_video

logger = logging.getLogger(__name__)

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


class MediaEngine(MediaEngineBase):
    def __init__(self, output_root: Optional[str] = None):
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.base_dir = base_dir
        self.output_root = output_root or os.path.join(base_dir, "output")
        os.makedirs(self.output_root, exist_ok=True)

    def _load_pipeline_settings(self):
        cfg_path = os.path.join(self.base_dir, "config", "settings.yaml")
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    pipe_cfg = (yaml.safe_load(f) or {}).get("pipeline", {})
                    return (
                        pipe_cfg.get("voice", DEFAULT_VOICE),
                        float(pipe_cfg.get("voice_speed", DEFAULT_SPEED)),
                        bool(pipe_cfg.get("burn_captions", False)),
                    )
            except Exception:
                pass
        return DEFAULT_VOICE, DEFAULT_SPEED, False

    def render(self, blueprint: MediaBlueprint) -> RenderResult:
        job_id = blueprint.job_id
        aspect_ratio = blueprint.aspect_ratio
        video_type = blueprint.video_type

        temp_job_dir = os.path.join(self.output_root, f"temp_{job_id}")
        os.makedirs(temp_job_dir, exist_ok=True)

        final_video_path = os.path.join(self.output_root, f"{job_id}.mp4")
        final_thumb_path = os.path.join(self.output_root, f"{job_id}_thumb.png")

        try:
            logger.info(f"=== Starting Media Engine Render for Job: {job_id} ({video_type}, {aspect_ratio}) ===")

            # Step 1: Generate voiceover audio & SRT subtitles
            logger.info("Generating voiceover audio...")
            voice_name, voice_speed, burn_captions = self._load_pipeline_settings()
            tts_results = generate_tts_for_slides(
                blueprint.slides,
                temp_job_dir,
                voice=voice_name,
                base_speed=voice_speed,
            )
            total_duration = sum(r[2] for r in tts_results)

            # Step 2: Generate thumbnail
            thumb_headline = blueprint.metadata.thumbnail_headline or blueprint.metadata.title[:35]
            thumb_prompt = blueprint.metadata.thumbnail_prompt
            logger.info("Generating high-converting thumbnail...")
            generate_thumbnail(thumb_headline, thumb_prompt, final_thumb_path)

            # Step 3: Render animated multi-color stickman clips + synced audio
            logger.info("Rendering universal stickman animation clips with synced audio...")
            story_context = f"{blueprint.metadata.title} {blueprint.metadata.description} {' '.join(blueprint.metadata.tags)}"
            total_slides = len(blueprint.slides)
            clip_paths = []
            for idx, (slide, (audio_path, srt_path, duration)) in enumerate(zip(blueprint.slides, tts_results), 1):
                clip_path = os.path.join(temp_job_dir, f"clip_{idx}.mp4")
                slide_dict = slide.model_dump() if hasattr(slide, "model_dump") else dict(slide)
                success = render_animated_slide_clip(
                    slide_data=slide_dict,
                    story_context=story_context,
                    slide_index=idx,
                    total_slides=total_slides,
                    audio_path=audio_path,
                    srt_path=srt_path,
                    duration=duration,
                    output_clip_path=clip_path,
                    aspect_ratio=aspect_ratio,
                    video_type=video_type,
                    burn_captions=burn_captions,
                )
                if not success or not os.path.exists(clip_path):
                    logger.warning(f"Stickman animator fallback triggered for slide {idx}; rendering static slide.")
                    fallback_imgs = render_slides([slide], aspect_ratio, temp_job_dir)
                    success = create_slide_clip(
                        image_path=fallback_imgs[0],
                        audio_path=audio_path,
                        srt_path=srt_path,
                        duration=duration,
                        output_clip_path=clip_path,
                        aspect_ratio=aspect_ratio,
                        burn_captions=burn_captions,
                    )
                if not success or not os.path.exists(clip_path):
                    raise RuntimeError(f"Failed to render slide clip {idx}")
                clip_paths.append(clip_path)

            # Step 5: Stitch clips & mix background music
            logger.info(f"Stitching {len(clip_paths)} clips into final production video...")
            bg_music = os.path.join(ASSETS_DIR, "bg_music.mp3")
            music_to_use = bg_music if os.path.exists(bg_music) else None

            stitched = assemble_final_video(
                clip_paths=clip_paths,
                output_video_path=final_video_path,
                bg_music_path=music_to_use
            )

            if not stitched or not os.path.exists(final_video_path):
                raise RuntimeError("Final video assembly failed")

            # Step 6: Cleanup temporary working directory
            try:
                shutil.rmtree(temp_job_dir, ignore_errors=True)
            except Exception as e:
                logger.debug(f"Temp cleanup notice: {e}")

            logger.info(f"=== Successfully rendered: {final_video_path} (Duration: {total_duration:.1f}s) ===")
            return RenderResult(
                video_path=final_video_path,
                thumbnail_path=final_thumb_path if os.path.exists(final_thumb_path) else "",
                duration_seconds=total_duration,
                success=True
            )

        except Exception as e:
            logger.error(f"Render pipeline failed for job {job_id}: {e}", exc_info=True)
            return RenderResult(
                video_path="",
                thumbnail_path="",
                duration_seconds=0.0,
                success=False,
                error_message=str(e)
            )
