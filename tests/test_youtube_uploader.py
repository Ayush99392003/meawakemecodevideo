import os
import tempfile
import pytest
from src.db.database import init_db, insert_topic, get_connection
from src.publisher.youtube_uploader import upload_video_to_youtube


@pytest.fixture
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_db(path)
    yield path
    if os.path.exists(path):
        os.remove(path)


def test_youtube_uploader_dry_run(temp_db):
    topic = {
        "url_hash": "hash_yt_test",
        "title": "Autonomous AI Agent Breakthrough",
        "source": "TechCrunch AI",
        "summary": "Summary of agent architecture.",
        "short_status": "PENDING",
        "deep_dive_used": 0
    }
    tid = insert_topic(topic, db_path=temp_db)

    # Fake video path
    video_path = os.path.join(tempfile.gettempdir(), "test_short.mp4")
    with open(video_path, "wb") as f:
        f.write(b"\x00" * 100)

    simulated_id = upload_video_to_youtube(
        video_path=video_path,
        title="Autonomous AI Agent Breakthrough #Shorts",
        description="Daily update on AI agents.",
        tags=["AI", "Tech"],
        video_type="SHORT",
        topic_ids=[tid],
        db_path=temp_db,
        dry_run=True
    )

    assert simulated_id is not None
    assert "dry_run" in simulated_id

    # Verify upload logged in database
    conn = get_connection(temp_db)
    cur = conn.cursor()
    cur.execute("SELECT * FROM uploads WHERE youtube_video_id = ?", (simulated_id,))
    upload_row = cur.fetchone()
    assert upload_row is not None
    assert upload_row["video_type"] == "SHORT"
    assert upload_row["title"] == "Autonomous AI Agent Breakthrough #Shorts"

    # Verify topic marked as UPLOADED
    cur.execute("SELECT short_status FROM topics WHERE id = ?", (tid,))
    topic_row = cur.fetchone()
    assert topic_row["short_status"] == "UPLOADED"

    conn.close()
    if os.path.exists(video_path):
        os.remove(video_path)


def test_youtube_uploader_deep_dive_dry_run(temp_db):
    tids = []
    for i in range(2):
        topic = {
            "url_hash": f"hash_deep_{i}",
            "title": f"Deep Dive Topic {i}",
            "source": "ArXiv",
            "summary": "Summary.",
            "short_status": "PENDING",
            "deep_dive_used": 0
        }
        tids.append(insert_topic(topic, db_path=temp_db))

    video_path = os.path.join(tempfile.gettempdir(), "test_deep.mp4")
    with open(video_path, "wb") as f:
        f.write(b"\x00" * 100)

    simulated_id = upload_video_to_youtube(
        video_path=video_path,
        title="Weekly AI Architectural Intelligence Review",
        description="Full deep dive.",
        tags=["AI", "DeepDive"],
        video_type="DEEP_DIVE",
        topic_ids=tids,
        db_path=temp_db,
        dry_run=True
    )

    assert simulated_id is not None

    conn = get_connection(temp_db)
    cur = conn.cursor()
    cur.execute("SELECT deep_dive_used FROM topics WHERE id IN (?, ?)", tuple(tids))
    rows = cur.fetchall()
    assert len(rows) == 2
    assert all(r["deep_dive_used"] == 1 for r in rows)
    conn.close()

    if os.path.exists(video_path):
        os.remove(video_path)
