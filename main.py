import os
import sys
import json
import argparse
import logging
from datetime import datetime, timezone
from typing import Any
from dotenv import load_dotenv

load_dotenv()

from src.db.database import (
    init_db,
    get_pending_shorts,
    get_unused_deep_dive_topics,
    update_short_status,
    mark_topics_deep_dive_used,
    record_daily_coverage,
    get_covered_topics_summary,
    format_covered_digest,
    save_daily_digest_markdown,
)
from src.ingestion.scraper import run_ingestion
from src.decision_engine.scorer import run_scoring
from src.content_planner.script_builder import (
    build_short_blueprint,
    build_deep_dive_blueprint
)
from src.media_engine.pipeline import MediaEngine
from src.publisher.youtube_uploader import upload_video_to_youtube

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("autonomous_agent")


def save_blueprint_json(blueprint: Any, output_dir: str = "output/blueprints") -> str:
    os.makedirs(output_dir, exist_ok=True)
    file_path = os.path.join(output_dir, f"{blueprint.job_id}.json")
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(blueprint.to_dict(), f, indent=2, ensure_ascii=False)
    logger.info(f"Saved MediaBlueprint JSON to: {file_path}")
    return file_path


def run_daily_shorts(dry_run: bool = False, max_shorts: int = 2) -> None:
    logger.info("=== Starting Daily Shorts Pipeline ===")
    init_db()

    # Step 1: Ingestion
    logger.info("Phase 1: Fetching and ingesting latest news...")
    run_ingestion()

    # Step 2: Decision Engine (Scoring)
    logger.info("Phase 2: Editorial scoring and routing...")
    run_scoring()

    # Step 3: Select top pending topics for shorts
    pending = get_pending_shorts(limit=max_shorts)
    if not pending:
        logger.info("No pending topics qualified for Daily Shorts at this time.")
        return

    logger.info(f"Selected {len(pending)} topic(s) for YouTube Shorts production.")
    media_engine = MediaEngine()

    for topic in pending:
        topic_id = topic["id"]
        logger.info(f"--- Processing Short for [{topic_id}] {topic['title']} ---")

        # Step 4: Content & Slide Blueprint Generator
        blueprint = build_short_blueprint(topic)
        save_blueprint_json(blueprint)

        if dry_run:
            logger.info(f"[DRY-RUN] Skipping media rendering and upload for topic {topic_id}.")
            update_short_status(topic_id, "RENDERED")
            continue

        # Step 5: Media Engine Render
        render_result = media_engine.render(blueprint)
        if not render_result.success:
            logger.error(f"Media render failed for topic {topic_id}: {render_result.error_message}")
            update_short_status(topic_id, "FAILED")
            continue

        # Mark rendered & record in daily covered summary so future runs don't repeat this story
        update_short_status(topic_id, "RENDERED")
        short_gist = blueprint.slides[0].narration_text if blueprint.slides else topic["title"]
        record_daily_coverage(topic_id, blueprint.metadata.title, short_gist, coverage_type="SHORT")

        # Step 6: YouTube Publisher
        upload_video_to_youtube(
            video_path=render_result.video_path,
            title=blueprint.metadata.title,
            description=blueprint.metadata.description,
            tags=blueprint.metadata.tags,
            video_type="SHORT",
            topic_ids=[topic_id],
            thumbnail_path=render_result.thumbnail_path,
            dry_run=dry_run
        )

    digest_path = save_daily_digest_markdown()
    logger.info(f"Updated daily covered summary at {digest_path}:\n" + format_covered_digest(get_covered_topics_summary()))


def run_deep_dive(dry_run: bool = False, hours: int = 72) -> None:
    logger.info("=== Starting 3-Day Deep-Dive Pipeline ===")
    init_db()

    # Step 1: Ingestion
    logger.info("Phase 1: Fetching and ingesting latest news...")
    run_ingestion()

    # Step 2: Decision Engine (Scoring)
    logger.info("Phase 2: Editorial scoring and routing...")
    run_scoring()

    # Step 3: Query all unused topics from the lookback period
    topics = get_unused_deep_dive_topics(hours=hours)
    if not topics:
        logger.info(f"No qualifying unused topics found in the last {hours} hours for Deep-Dive.")
        return

    logger.info(f"Compiling Deep-Dive blueprint from {len(topics)} topic(s)...")
    topic_ids = [t["id"] for t in topics]

    # Step 4: Content & Slide Blueprint Generator
    blueprint = build_deep_dive_blueprint(topics)
    save_blueprint_json(blueprint)

    if dry_run:
        logger.info(f"[DRY-RUN] Skipping media rendering and upload for {len(topics)} topic(s).")
        mark_topics_deep_dive_used(topic_ids)
        return

    # Step 5: Media Engine Render
    media_engine = MediaEngine()
    render_result = media_engine.render(blueprint)
    if not render_result.success:
        logger.error(f"Deep-dive media render failed: {render_result.error_message}")
        return

    mark_topics_deep_dive_used(topic_ids)
    deep_gist = blueprint.slides[0].narration_text if blueprint.slides else blueprint.metadata.title
    record_daily_coverage(topic_ids[0] if topic_ids else None, blueprint.metadata.title, deep_gist, coverage_type="DEEP_DIVE")

    # Step 6: YouTube Publisher
    upload_video_to_youtube(
        video_path=render_result.video_path,
        title=blueprint.metadata.title,
        description=blueprint.metadata.description,
        tags=blueprint.metadata.tags,
        video_type="DEEP_DIVE",
        topic_ids=topic_ids,
        thumbnail_path=render_result.thumbnail_path,
        dry_run=dry_run
    )

    digest_path = save_daily_digest_markdown()
    logger.info(f"Updated daily covered summary at {digest_path}:\n" + format_covered_digest(get_covered_topics_summary()))


def main():
    parser = argparse.ArgumentParser(description="Autonomous YouTube Content Agent Orchestrator")
    parser.add_argument(
        "--mode",
        choices=["daily_shorts", "deep_dive"],
        required=True,
        help="Pipeline execution mode: daily_shorts or deep_dive"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run ingestion, scoring, and blueprint generation, saving JSON locally without uploading"
    )
    args = parser.parse_args()

    if args.mode == "daily_shorts":
        run_daily_shorts(dry_run=args.dry_run)
    elif args.mode == "deep_dive":
        run_deep_dive(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
