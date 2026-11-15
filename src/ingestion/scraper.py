import os
import re
import hashlib
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional
import yaml
import feedparser

try:
    import trafilatura
except ImportError:
    trafilatura = None

from bs4 import BeautifulSoup
import requests
from src.db.database import (
    topic_exists,
    insert_topic,
    get_covered_topics_summary,
    format_covered_digest,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def compute_url_hash(url: str) -> str:
    canonical = url.strip().split("#")[0].rstrip("/")
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_sources_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    if not config_path:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        config_path = os.path.join(base_dir, "config", "sources.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _clean_extracted_text(text: str) -> str:
    cleaned = text.strip()
    # Strip ArXiv page header boilerplate before "Abstract:"
    if "Abstract:" in cleaned[:600]:
        idx = cleaned.find("Abstract:")
        cleaned = cleaned[idx + len("Abstract:"):].strip()
    return cleaned


def extract_full_text(url: str, raw_summary: str = "") -> str:
    # Try trafilatura first for clean extraction
    if trafilatura:
        try:
            downloaded = trafilatura.fetch_url(url)
            if downloaded:
                extracted = trafilatura.extract(downloaded, include_comments=False)
                if extracted and len(extracted.strip()) > 100:
                    return _clean_extracted_text(extracted)
        except Exception as e:
            logger.debug(f"Trafilatura failed for {url}: {e}")

    # Fallback to BeautifulSoup or raw_summary
    if raw_summary:
        soup = BeautifulSoup(raw_summary, "html.parser")
        text = soup.get_text(separator=" ").strip()
        if len(text) > 80:
            return text

    try:
        resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            paragraphs = [p.get_text() for p in soup.find_all("p")]
            body = " ".join(paragraphs).strip()
            if body:
                return body[:4000]
    except Exception as e:
        logger.debug(f"Direct request extraction failed for {url}: {e}")

    return raw_summary[:1000] if raw_summary else "No detailed summary available."


def parse_published_date(entry: Any) -> datetime:
    for attr in ["published_parsed", "updated_parsed", "created_parsed"]:
        parsed = getattr(entry, attr, None)
        if parsed:
            try:
                return datetime(*parsed[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    return datetime.now(timezone.utc)


STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "after",
    "about", "says", "said", "new", "its", "are", "was", "were", "will", "how",
    "why", "what", "who", "when", "can", "you", "your", "out", "now", "more", "than"
}


def _significant_tokens(text: str) -> set:
    tokens = set(re.findall(r"[a-z0-9]{3,}", (text or "").lower()))
    return tokens - STOP_WORDS


def _find_covered_match(title: str, covered_items: List[Dict[str, Any]]) -> Optional[str]:
    t_tokens = _significant_tokens(title)
    if len(t_tokens) < 3:
        return None
    for item in covered_items:
        c_tokens = _significant_tokens(f"{item.get('title', '')} {item.get('short_summary', '')}")
        if not c_tokens:
            continue
        overlap = len(t_tokens & c_tokens) / float(len(t_tokens))
        if overlap >= 0.60:
            return item.get("title", "")
    return None


def fetch_and_ingest_feed(
    feed_info: Dict[str, Any],
    lookback_hours: int = 24,
    max_items: int = 15,
    db_path: Optional[str] = None,
    covered_items: Optional[List[Dict[str, Any]]] = None
) -> int:
    name = feed_info.get("name", "Unknown Feed")
    url = feed_info.get("url")
    if not url:
        return 0

    logger.info(f"Fetching RSS feed: {name} ({url})")
    try:
        feed = feedparser.parse(url)
    except Exception as e:
        logger.error(f"Failed to parse feed {name}: {e}")
        return 0

    cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    ingested_count = 0
    covered_list = covered_items if covered_items is not None else []

    for entry in feed.entries:
        link = getattr(entry, "link", None)
        title = getattr(entry, "title", "").strip()
        if not link or not title:
            continue

        url_hash = compute_url_hash(link)
        if topic_exists(url_hash, db_path=db_path):
            continue

        matched_covered = _find_covered_match(title, covered_list)
        if matched_covered:
            logger.info(f"Skipping already-covered angle '{title[:55]}...' (matches '{matched_covered[:45]}...')")
            continue

        pub_date = parse_published_date(entry)
        # Only skip if clearly older than lookback_hours
        if pub_date < cutoff_time and (datetime.now(timezone.utc) - pub_date).total_seconds() > (lookback_hours * 3600):
            continue

        raw_summary = getattr(entry, "summary", "") or getattr(entry, "description", "")
        clean_text = extract_full_text(link, raw_summary=raw_summary)

        topic_data = {
            "url_hash": url_hash,
            "title": title,
            "source": name,
            "summary": clean_text[:5000],
            "published_at": pub_date.isoformat(),
            "short_status": "PENDING",
            "deep_dive_used": 0
        }

        topic_id = insert_topic(topic_data, db_path=db_path)
        if topic_id:
            ingested_count += 1
            logger.info(f"Ingested [{topic_id}] {title[:60]}... ({name})")
            if ingested_count >= max_items:
                break

    return ingested_count


def run_ingestion(config_path: Optional[str] = None, db_path: Optional[str] = None, lookback_hours: int = 24) -> int:
    config = load_sources_config(config_path)
    sources = config.get("sources", [])
    covered_items = get_covered_topics_summary(hours=72, db_path=db_path)
    if covered_items:
        logger.info("Already Covered Recently (skipping duplicate angles during scrape):\n" + format_covered_digest(covered_items))
    total_ingested = 0

    for src in sources:
        if src.get("enabled", True):
            count = fetch_and_ingest_feed(
                src,
                lookback_hours=lookback_hours,
                db_path=db_path,
                covered_items=covered_items
            )
            total_ingested += count

    logger.info(f"Ingestion complete. Total new topics ingested: {total_ingested}")
    return total_ingested
