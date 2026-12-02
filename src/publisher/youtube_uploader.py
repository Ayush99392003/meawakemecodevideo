import os
import json
import logging
from typing import List, Dict, Any, Optional
import yaml

try:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
except ImportError:
    build = None
    MediaFileUpload = None
    Credentials = None
    Request = None

from src.db.database import log_upload, update_short_status, mark_topics_deep_dive_used

logger = logging.getLogger(__name__)


def load_settings(config_path: Optional[str] = None) -> Dict[str, Any]:
    if not config_path:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        config_path = os.path.join(base_dir, "config", "settings.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_youtube_client() -> Optional[Any]:
    token_json_str = os.getenv("YOUTUBE_TOKEN_JSON")
    if not token_json_str:
        logger.warning("YOUTUBE_TOKEN_JSON environment variable not found.")
        return None

    if not Credentials:
        logger.warning("Google API client libraries are not available.")
        return None

    try:
        token_data = json.loads(token_json_str)
        creds = Credentials.from_authorized_user_info(token_data)

        if creds.expired and creds.refresh_token:
            logger.info("YouTube access token expired. Refreshing token via OAuth2...")
            creds.refresh(Request())

        return build("youtube", "v3", credentials=creds)
    except Exception as e:
        logger.error(f"Failed to authenticate YouTube client: {e}")
        return None


def upload_video_to_youtube(
    video_path: str,
    title: str,
    description: str,
    tags: List[str],
    video_type: str,
    topic_ids: List[int],
    thumbnail_path: Optional[str] = None,
    settings_path: Optional[str] = None,
    db_path: Optional[str] = None,
    dry_run: bool = False
) -> Optional[str]:
    settings = load_settings(settings_path)
    publishing_cfg = settings.get("publishing", {})
    privacy_status = publishing_cfg.get("privacy_status", "private")
    category_id = str(publishing_cfg.get("category_id", "28"))
    default_tags = publishing_cfg.get("default_tags", [])

    final_tags = list(set(tags + default_tags))
    final_desc = description

    if video_type == "SHORT":
        if "#Shorts" not in final_desc:
            final_desc += "\n\n#Shorts"
        if "Shorts" not in final_tags:
            final_tags.append("Shorts")

    if dry_run:
        simulated_id = f"dry_run_{video_type.lower()}_{os.path.basename(video_path)}"
        logger.info(f"[DRY-RUN] Simulating YouTube upload for '{title}' (ID: {simulated_id})")
        log_upload(video_type, simulated_id, title, topic_ids, db_path=db_path)
        if video_type == "SHORT":
            for tid in topic_ids:
                update_short_status(tid, "UPLOADED", db_path=db_path)
        else:
            mark_topics_deep_dive_used(topic_ids, db_path=db_path)
        return simulated_id

    youtube = get_youtube_client()
    if not youtube:
        logger.warning("No valid YouTube client available. Skipping actual upload (saving to state as PENDING/LOCAL).")
        return None

    body = {
        "snippet": {
            "title": title[:100],
            "description": final_desc[:5000],
            "tags": final_tags[:50],
            "categoryId": category_id
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False
        }
    }

    try:
        logger.info(f"Uploading '{title}' to YouTube (privacy: {privacy_status})...")
        media = MediaFileUpload(video_path, mimetype="video/mp4", chunksize=-1, resumable=True)
        request = youtube.videos().insert(
            part=",".join(body.keys()),
            body=body,
            media_body=media
        )

        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                logger.info(f"Uploaded {int(status.progress() * 100)}%...")

        video_id = response.get("id")
        logger.info(f"Upload complete! YouTube Video ID: {video_id}")

        # Set thumbnail if available
        if thumbnail_path and os.path.exists(thumbnail_path) and video_id:
            try:
                logger.info(f"Setting custom thumbnail for video {video_id}...")
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(thumbnail_path, mimetype="image/png")
                ).execute()
            except Exception as e:
                logger.warning(f"Could not set custom thumbnail ({e})")

        # Record in database
        log_upload(video_type, video_id, title, topic_ids, db_path=db_path)
        if video_type == "SHORT":
            for tid in topic_ids:
                update_short_status(tid, "UPLOADED", db_path=db_path)
        else:
            mark_topics_deep_dive_used(topic_ids, db_path=db_path)

        return video_id

    except Exception as e:
        logger.error(f"YouTube upload failed: {e}")
        if video_type == "SHORT":
            for tid in topic_ids:
                update_short_status(tid, "FAILED", db_path=db_path)
        return None
