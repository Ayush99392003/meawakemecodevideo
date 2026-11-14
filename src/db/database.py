import sqlite3
import os
import json
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "state.db")


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    conn = get_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS topics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url_hash TEXT UNIQUE NOT NULL,
        title TEXT NOT NULL,
        source TEXT NOT NULL,
        summary TEXT,
        published_at TIMESTAMP,
        impact_score INTEGER,
        depth_score INTEGER,
        route_decision TEXT,
        short_status TEXT DEFAULT 'PENDING',
        deep_dive_used BOOLEAN DEFAULT 0,
        reasoning TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS uploads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        video_type TEXT NOT NULL,
        youtube_video_id TEXT,
        title TEXT NOT NULL,
        topic_ids TEXT NOT NULL,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS daily_coverage (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        coverage_date TEXT NOT NULL,
        topic_id INTEGER,
        title TEXT NOT NULL,
        short_summary TEXT NOT NULL,
        coverage_type TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    conn.commit()
    conn.close()


def topic_exists(url_hash: str, db_path: Optional[str] = None) -> bool:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM topics WHERE url_hash = ?", (url_hash,))
    row = cursor.fetchone()
    conn.close()
    return row is not None


def insert_topic(topic: Dict[str, Any], db_path: Optional[str] = None) -> Optional[int]:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    try:
        cursor.execute("""
        INSERT INTO topics (
            url_hash, title, source, summary, published_at,
            short_status, deep_dive_used, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            topic["url_hash"],
            topic["title"],
            topic["source"],
            topic.get("summary", ""),
            topic.get("published_at", datetime.now(timezone.utc).isoformat()),
            topic.get("short_status", "PENDING"),
            topic.get("deep_dive_used", 0),
            datetime.now(timezone.utc).isoformat()
        ))
        conn.commit()
        topic_id = cursor.lastrowid
        return topic_id
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def get_unscored_topics(limit: int = 50, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM topics
        WHERE route_decision IS NULL
        ORDER BY created_at DESC
        LIMIT ?
    """, (limit,))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows


def update_topic_score(
    topic_id: int,
    impact_score: int,
    depth_score: int,
    route_decision: str,
    reasoning: Optional[str] = None,
    db_path: Optional[str] = None
) -> None:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE topics
        SET impact_score = ?, depth_score = ?, route_decision = ?, reasoning = ?
        WHERE id = ?
    """, (impact_score, depth_score, route_decision, reasoning, topic_id))
    conn.commit()
    conn.close()


def get_pending_shorts(limit: int = 2, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM topics
        WHERE short_status = 'PENDING'
          AND route_decision IN ('SHORT_ONLY', 'SHORT_AND_DEEP_DIVE')
        ORDER BY impact_score DESC, created_at DESC
        LIMIT ?
    """, (limit,))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows


def update_short_status(topic_id: int, status: str, db_path: Optional[str] = None) -> None:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE topics
        SET short_status = ?
        WHERE id = ?
    """, (status, topic_id))
    conn.commit()
    conn.close()


def get_unused_deep_dive_topics(hours: int = 72, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM topics
        WHERE deep_dive_used = 0
          AND route_decision IN ('SHORT_AND_DEEP_DIVE', 'SHORT_ONLY')
          AND datetime(created_at) >= datetime('now', ?)
        ORDER BY 
          CASE WHEN route_decision = 'SHORT_AND_DEEP_DIVE' THEN 0 ELSE 1 END,
          impact_score DESC,
          depth_score DESC
    """, (f"-{hours} hours",))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows


def mark_topics_deep_dive_used(topic_ids: List[int], db_path: Optional[str] = None) -> None:
    if not topic_ids:
        return
    conn = get_connection(db_path)
    cursor = conn.cursor()
    placeholders = ",".join("?" for _ in topic_ids)
    cursor.execute(f"""
        UPDATE topics
        SET deep_dive_used = 1
        WHERE id IN ({placeholders})
    """, topic_ids)
    conn.commit()
    conn.close()


def log_upload(
    video_type: str,
    youtube_video_id: str,
    title: str,
    topic_ids: List[int],
    db_path: Optional[str] = None
) -> int:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO uploads (video_type, youtube_video_id, title, topic_ids, uploaded_at)
        VALUES (?, ?, ?, ?, ?)
    """, (
        video_type,
        youtube_video_id,
        title,
        json.dumps(topic_ids),
        datetime.now(timezone.utc).isoformat()
    ))
    conn.commit()
    upload_id = cursor.lastrowid
    conn.close()
    return upload_id


def get_recent_uploads(limit: int = 20, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM uploads ORDER BY uploaded_at DESC LIMIT ?", (limit,))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows


def record_daily_coverage(
    topic_id: Optional[int],
    title: str,
    short_summary: str,
    coverage_type: str = "SHORT",
    coverage_date: Optional[str] = None,
    db_path: Optional[str] = None
) -> int:
    conn = get_connection(db_path)
    cursor = conn.cursor()
    c_date = coverage_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    clean_summary = " ".join((short_summary or title).split())[:240]
    cursor.execute("""
        INSERT INTO daily_coverage (coverage_date, topic_id, title, short_summary, coverage_type, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        c_date,
        topic_id,
        title,
        clean_summary,
        coverage_type,
        datetime.now(timezone.utc).isoformat()
    ))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_covered_topics_summary(hours: int = 72, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Returns a deduplicated list of recently covered stories (from daily_coverage and
    topics already rendered/uploaded/used in deep dives) within the lookback window.
    """
    conn = get_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT coverage_date, topic_id, title, short_summary, coverage_type, created_at
        FROM daily_coverage
        WHERE datetime(created_at) >= datetime('now', ?)
        ORDER BY created_at DESC
    """, (f"-{hours} hours",))
    cov_rows = [dict(row) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT id AS topic_id, title, summary, short_status, deep_dive_used, created_at
        FROM topics
        WHERE (
            short_status IN ('RENDERED', 'UPLOADED')
            OR (deep_dive_used = 1 AND route_decision IN ('SHORT_AND_DEEP_DIVE', 'SHORT_ONLY'))
        )
          AND datetime(created_at) >= datetime('now', ?)
        ORDER BY created_at DESC
    """, (f"-{hours} hours",))
    topic_rows = [dict(row) for row in cursor.fetchall()]
    conn.close()

    seen_keys = set()
    combined: List[Dict[str, Any]] = []

    for row in cov_rows:
        key = row.get("topic_id") or row["title"].strip().lower()
        if key in seen_keys:
            continue
        seen_keys.add(key)
        combined.append(row)

    for row in topic_rows:
        key = row["topic_id"]
        if key in seen_keys:
            continue
        seen_keys.add(key)
        c_date = str(row.get("created_at") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cov_type = "SHORT" if row.get("short_status") in ("RENDERED", "UPLOADED") else "DEEP_DIVE"
        raw_sum = " ".join((row.get("summary") or row["title"]).split())[:200]
        combined.append({
            "coverage_date": c_date,
            "topic_id": row["topic_id"],
            "title": row["title"],
            "short_summary": raw_sum,
            "coverage_type": cov_type,
            "created_at": row.get("created_at", "")
        })

    return combined


def format_covered_digest(covered_items: List[Dict[str, Any]], max_items: int = 15) -> str:
    if not covered_items:
        return "None yet."
    lines = []
    for item in covered_items[:max_items]:
        c_date = item.get("coverage_date", "")
        c_type = item.get("coverage_type", "VIDEO")
        title = item.get("title", "")
        summary = item.get("short_summary", "")
        lines.append(f"- [{c_date} | {c_type}] {title}: {summary}")
    return "\n".join(lines)


def save_daily_digest_markdown(
    digest_path: Optional[str] = None,
    hours: int = 72,
    db_path: Optional[str] = None
) -> str:
    if not digest_path:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        digest_path = os.path.join(base_dir, "data", "daily_covered_summary.md")
    os.makedirs(os.path.dirname(digest_path), exist_ok=True)

    covered = get_covered_topics_summary(hours=hours, db_path=db_path)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    lines = [
        f"# Already Covered News Summary (Updated {today_str} UTC)",
        "",
        f"Stories covered within the last {hours} hours (used to prevent duplicate coverage during scraping & scoring):",
        "",
    ]
    if not covered:
        lines.append("_No stories covered yet._")
    else:
        for item in covered:
            lines.append(f"- **[{item.get('coverage_date')} | {item.get('coverage_type')}] {item.get('title')}** — {item.get('short_summary')}")

    with open(digest_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return digest_path
