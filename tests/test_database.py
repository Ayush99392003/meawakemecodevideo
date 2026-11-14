import os
import tempfile
import pytest
from src.db.database import (
    init_db,
    insert_topic,
    topic_exists,
    get_unscored_topics,
    update_topic_score,
    get_pending_shorts,
    update_short_status,
    get_unused_deep_dive_topics,
    mark_topics_deep_dive_used,
    log_upload,
    record_daily_coverage,
    get_covered_topics_summary,
    format_covered_digest,
    save_daily_digest_markdown,
)
from src.ingestion.scraper import _find_covered_match
from src.decision_engine.scorer import fallback_heuristic_score


@pytest.fixture
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_db(path)
    yield path
    if os.path.exists(path):
        os.remove(path)


def test_init_and_insert_topic(temp_db):
    topic = {
        "url_hash": "hash_123",
        "title": "GPT-5 Architecture Breakdown",
        "source": "TechCrunch AI",
        "summary": "Deep architectural analysis of transformer reasoning.",
        "short_status": "PENDING",
        "deep_dive_used": 0
    }
    tid = insert_topic(topic, db_path=temp_db)
    assert tid is not None
    assert topic_exists("hash_123", db_path=temp_db)

    # Duplicate should not re-insert
    dup_id = insert_topic(topic, db_path=temp_db)
    assert dup_id is None


def test_scoring_and_routing_flow(temp_db):
    topic = {
        "url_hash": "hash_scoring",
        "title": "Quantum AI SOTA Model Released",
        "source": "ArXiv AI",
        "summary": "Full benchmarks showing 3x speedup.",
        "short_status": "PENDING",
        "deep_dive_used": 0
    }
    tid = insert_topic(topic, db_path=temp_db)

    unscored = get_unscored_topics(db_path=temp_db)
    assert len(unscored) == 1
    assert unscored[0]["id"] == tid

    # Score topic
    update_topic_score(
        topic_id=tid,
        impact_score=9,
        depth_score=8,
        route_decision="SHORT_AND_DEEP_DIVE",
        reasoning="Major breakthrough with rigorous benchmarks.",
        db_path=temp_db
    )

    unscored_after = get_unscored_topics(db_path=temp_db)
    assert len(unscored_after) == 0

    pending = get_pending_shorts(limit=5, db_path=temp_db)
    assert len(pending) == 1
    assert pending[0]["id"] == tid
    assert pending[0]["impact_score"] == 9

    # Update status to UPLOADED
    update_short_status(tid, "UPLOADED", db_path=temp_db)
    pending_after = get_pending_shorts(limit=5, db_path=temp_db)
    assert len(pending_after) == 0


def test_deep_dive_topics_and_upload_log(temp_db):
    topic = {
        "url_hash": "hash_deep",
        "title": "Autonomous Agent Swarms Paper",
        "source": "ArXiv AI",
        "summary": "Novel multi-agent coordination protocol.",
        "short_status": "PENDING",
        "deep_dive_used": 0
    }
    tid = insert_topic(topic, db_path=temp_db)
    update_topic_score(
        topic_id=tid,
        impact_score=8,
        depth_score=9,
        route_decision="SHORT_AND_DEEP_DIVE",
        reasoning="In-depth multi-agent technical study.",
        db_path=temp_db
    )

    deep_topics = get_unused_deep_dive_topics(hours=72, db_path=temp_db)
    assert len(deep_topics) == 1
    assert deep_topics[0]["id"] == tid

    # Log upload and mark used
    upload_id = log_upload("DEEP_DIVE", "yt_video_999", "Deep Dive AI Swarms", [tid], db_path=temp_db)
    assert upload_id is not None
    mark_topics_deep_dive_used([tid], db_path=temp_db)

    deep_topics_after = get_unused_deep_dive_topics(hours=72, db_path=temp_db)
    assert len(deep_topics_after) == 0


def test_daily_coverage_summary_and_duplicate_guard(temp_db):
    tid = insert_topic({
        "url_hash": "hash_cov_1",
        "title": "Nvidia CEO Jensen Huang testifies at Senate hearing",
        "source": "TechCrunch AI",
        "summary": "Jensen Huang defended Nvidia chip exports during Senate testimony.",
    }, db_path=temp_db)

    record_daily_coverage(
        topic_id=tid,
        title="Jensen Huang Breaks Silence On Senate Hearing",
        short_summary="Nvidia CEO addressed chip export leaks and board rumors.",
        coverage_type="SHORT",
        db_path=temp_db,
    )

    covered = get_covered_topics_summary(hours=72, db_path=temp_db)
    assert len(covered) == 1
    digest = format_covered_digest(covered)
    assert "Jensen Huang Breaks Silence" in digest

    # Duplicate angle from another outlet should be detected by scraper & penalized by scorer
    match = _find_covered_match("Jensen Huang Senate Hearing: Board Rumors and Chip Leaks", covered)
    assert match is not None

    score = fallback_heuristic_score(
        "Jensen Huang Senate Hearing: Board Rumors and Chip Leaks",
        "Nvidia CEO spoke at the Senate hearing.",
        covered_items=covered,
    )
    assert score.impact_score <= 5
    assert "Already covered" in score.reasoning

    md_path = temp_db + ".md"
    try:
        save_daily_digest_markdown(digest_path=md_path, hours=72, db_path=temp_db)
        assert os.path.exists(md_path)
        with open(md_path, "r", encoding="utf-8") as f:
            assert "Jensen Huang Breaks Silence" in f.read()
    finally:
        if os.path.exists(md_path):
            os.remove(md_path)
