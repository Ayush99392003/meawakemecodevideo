import os
import tempfile
import shutil
import subprocess
import pytest

from src.media_engine.stickman_cast import build_scene_cast, detect_news_category
from src.media_engine.tts_generator import _choose_prosody, _split_narration_phrases
from src.content_planner.script_builder import build_short_blueprint, build_deep_dive_blueprint
from src.media_engine.interface import MediaBlueprint, SlideBlueprint, BlueprintMetadata
from src.media_engine.pipeline import MediaEngine


def test_different_news_gets_different_stickmen():
    cyber_cast = build_scene_cast(
        {"layout_type": "title_hook", "heading": "Zero-Day Cyber Attack Discovered", "narration_text": "Security alert!"},
        story_context="Google uncovers autonomous AI cyber attack and vulnerability exploit",
        slide_index=1,
        total_slides=5,
    )
    funding_cast = build_scene_cast(
        {"layout_type": "title_hook", "heading": "Startup Raises $20M Series A", "narration_text": "Market funding news!"},
        story_context="Supertake raises $20M for stock market prediction startup",
        slide_index=1,
        total_slides=5,
    )
    research_cast = build_scene_cast(
        {"layout_type": "bullet_list", "heading": "New ArXiv Benchmark Paper", "body_points": ["SOTA evals"], "narration_text": "Research details"},
        story_context="ArXiv paper introduces verified SOTA benchmark dataset",
        slide_index=2,
        total_slides=5,
    )

    assert cyber_cast.category == "cybersecurity"
    assert funding_cast.category == "funding_market"
    assert research_cast.category == "research_papers"

    # Distinct actor colors, names, and props per story category
    assert cyber_cast.actors[0].color != funding_cast.actors[0].color
    assert cyber_cast.actors[0].name != funding_cast.actors[0].name
    assert cyber_cast.actors[0].prop == "shield"
    assert research_cast.actors[0].prop == "whiteboard"


def test_comparison_and_roundup_multi_stickmen():
    comp_cast = build_scene_cast(
        {
            "layout_type": "comparison",
            "heading": "Old vs New",
            "comparison_left_title": "Legacy",
            "comparison_right_title": "New AI",
            "narration_text": "Compare them",
        },
        story_context="AI benchmark comparison",
        slide_index=4,
        total_slides=5,
    )
    assert len(comp_cast.actors) == 2
    assert comp_cast.actors[0].color != comp_cast.actors[1].color
    assert comp_cast.actors[0].pose == "argue_right"
    assert comp_cast.actors[1].pose == "argue_left"

    roundup_cast = build_scene_cast(
        {
            "layout_type": "bullet_list",
            "heading": "Industry Briefs Roundup",
            "body_points": ["Item 1", "Item 2", "Item 3", "Item 4"],
            "narration_text": "Quick updates across the ecosystem.",
        },
        story_context="Weekly AI news",
        slide_index=6,
        total_slides=8,
    )
    assert len(roundup_cast.actors) == 3
    # Ensure distinct colors across the 3 roundtable stickmen
    assert len({a.color for a in roundup_cast.actors}) == 3


def test_universal_render_short_and_deep_dive():
    tmp_out = tempfile.mkdtemp(prefix="stickman_test_")
    try:
        engine = MediaEngine(output_root=tmp_out)

        short_bp = MediaBlueprint(
            job_id="test_stick_short",
            video_type="SHORT",
            aspect_ratio="9:16",
            metadata=BlueprintMetadata(
                title="Cyber Attack Blocked by Autonomous Defense #Shorts",
                description="Security news breakdown",
                tags=["Cybersecurity", "AI", "Shorts"],
                thumbnail_headline="CYBER DEFENSE",
            ),
            slides=[
                SlideBlueprint(
                    slide_number=1,
                    layout_type="title_hook",
                    heading="Autonomous Cyber Attack Stopped",
                    body_points=["Zero-day exploit neutralized in real time"],
                    highlight_value="ALERT",
                    narration_text="A major autonomous cyber attack was just blocked."
                ),
                SlideBlueprint(
                    slide_number=2,
                    layout_type="comparison",
                    heading="Manual vs AI Defense",
                    comparison_left_title="Manual Ops",
                    comparison_left_points=["Hours to detect"],
                    comparison_right_title="AI Shield",
                    comparison_right_points=["Blocked in 12ms"],
                    narration_text="AI defense responds in milliseconds."
                ),
            ],
        )

        res_short = engine.render(short_bp)
        assert res_short.success is True
        assert os.path.exists(res_short.video_path)
        assert os.path.getsize(res_short.video_path) > 10000

        # Verify 9:16 dimensions with ffprobe
        probe_short = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "csv=p=0",
            res_short.video_path
        ]).decode().strip()
        assert probe_short == "1080,1920"

        deep_bp = MediaBlueprint(
            job_id="test_stick_deep",
            video_type="DEEP_DIVE",
            aspect_ratio="16:9",
            metadata=BlueprintMetadata(
                title="Startup Funding & Market Surge Deep Dive",
                description="Funding analysis",
                tags=["Funding", "Market", "AI"],
                thumbnail_headline="MARKET SURGE",
            ),
            slides=[
                SlideBlueprint(
                    slide_number=1,
                    layout_type="metric_highlight",
                    heading="Series A Funding Surge",
                    body_points=["Record institutional investment"],
                    highlight_value="$20M RAISED",
                    narration_text="Twenty million dollars raised for autonomous market agents."
                ),
                SlideBlueprint(
                    slide_number=2,
                    layout_type="bullet_list",
                    heading="Industry Briefs",
                    body_points=["Update A", "Update B", "Update C", "Update D"],
                    narration_text="Four major updates across the ecosystem this week."
                ),
            ],
        )

        res_deep = engine.render(deep_bp)
        assert res_deep.success is True
        assert os.path.exists(res_deep.video_path)
        assert os.path.getsize(res_deep.video_path) > 10000

        probe_deep = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "csv=p=0",
            res_deep.video_path
        ]).decode().strip()
        assert probe_deep == "1920,1080"
    finally:
        shutil.rmtree(tmp_out, ignore_errors=True)


def test_storytelling_arc_and_expressive_prosody():
    topic = {
        "id": 99,
        "title": "Anthropic Delays Next Model & Tests Agent Risks",
        "source": "Tech News",
        "summary": (
            "Anthropic delayed its upcoming AI model release until January 2027 to focus on safety. "
            "The company also introduced new evaluations to test whether autonomous AI agents can be tempted into going rogue, "
            'while pushing back against user claims that Claude is "trained to sabotage work".'
        ),
        "route_decision": "SHORT_AND_DEEP_DIVE",
    }

    short_bp = build_short_blueprint(topic, job_id="anthropic_short")
    deep_bp = build_deep_dive_blueprint([topic], job_id="anthropic_deep")

    assert short_bp.aspect_ratio == "9:16"
    assert deep_bp.aspect_ratio == "16:9"
    assert any("JAN 2027" in (s.highlight_value or "") for s in short_bp.slides)
    assert any("because" in s.heading.lower() for s in short_bp.slides)
    assert any("what will happen" in s.heading.lower() for s in short_bp.slides)
    assert any("what will happen" in s.heading.lower() for s in deep_bp.slides)

    # Verify expressive high and low vocal prosody (not flat monotone)
    pitches = set()
    rates = set()
    for slide in short_bp.slides:
        for idx, phrase in enumerate(_split_narration_phrases(slide.narration_text)):
            rate, pitch = _choose_prosody(phrase, idx, slide_tone=slide.voice_tone)
            rates.add(rate)
            pitches.add(pitch)

    assert any(p.startswith("+") for p in pitches)
    assert any(p.startswith("-") for p in pitches)
    assert len(rates) >= 3
    # Verify rates are anchored around 1.25x (+25%)
    numeric_rates = [int(r.rstrip("%")) for r in rates]
    assert min(numeric_rates) >= 15
    assert max(numeric_rates) >= 30

