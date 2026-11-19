import pytest
from src.decision_engine.scorer import calculate_route_decision, fallback_heuristic_score
from src.content_planner.script_builder import (
    build_short_blueprint,
    build_deep_dive_blueprint
)


def test_routing_rules():
    settings = {
        "scoring": {
            "min_impact_threshold": 7,
            "short_only": {"min_impact": 7, "max_depth": 7},
            "deep_dive": {"min_impact": 8, "min_depth": 8, "solo_impact": 9}
        }
    }

    # Low impact -> SKIP
    assert calculate_route_decision(5, 5, settings) == "SKIP"
    assert calculate_route_decision(6, 9, settings) == "SKIP"

    # High impact, low depth -> SHORT_ONLY
    assert calculate_route_decision(7, 5, settings) == "SHORT_ONLY"
    assert calculate_route_decision(7, 7, settings) == "SHORT_ONLY"

    # High impact, high depth -> SHORT_AND_DEEP_DIVE
    assert calculate_route_decision(8, 8, settings) == "SHORT_AND_DEEP_DIVE"
    assert calculate_route_decision(9, 3, settings) == "SHORT_AND_DEEP_DIVE"


def test_heuristic_scorer():
    title = "OpenAI Releases GPT-5 with Revolutionary Reasoning Benchmarks"
    summary = "The new architecture achieves 3x speedup on complex tasks with 99.4% benchmark accuracy."
    score = fallback_heuristic_score(title, summary)
    assert score.impact_score >= 8
    assert score.depth_score >= 7
    assert len(score.reasoning) > 10


def test_short_blueprint_contract():
    topic = {
        "id": 42,
        "title": "DeepSeek-V3 Unveiled: Massive MoE Breakthrough",
        "source": "TechNews",
        "summary": "DeepSeek-V3 achieves SOTA performance across mathematical benchmarks with ultra-low latency.",
        "route_decision": "SHORT_AND_DEEP_DIVE"
    }
    blueprint = build_short_blueprint(topic, job_id="test_short_01")

    assert blueprint.job_id == "test_short_01"
    assert blueprint.video_type == "SHORT"
    assert blueprint.aspect_ratio == "9:16"
    assert 4 <= len(blueprint.slides) <= 6
    assert blueprint.metadata.title != ""
    assert "#Shorts" in blueprint.metadata.title or "Shorts" in blueprint.metadata.tags

    for slide in blueprint.slides:
        assert slide.layout_type in ["title_hook", "bullet_list", "metric_highlight", "comparison"]
        assert len(slide.narration_text) > 10

    # Ensure JSON serializable matching exact contract
    d = blueprint.to_dict()
    assert "slides" in d
    assert "metadata" in d
    assert d["aspect_ratio"] == "9:16"


def test_deep_dive_blueprint_contract():
    topics = [
        {
            "id": 1,
            "title": "Llama 4 Frontier Model Training Run",
            "source": "Meta AI",
            "summary": "Meta demonstrates scalable MoE training with 1M token context window.",
            "route_decision": "SHORT_AND_DEEP_DIVE"
        },
        {
            "id": 2,
            "title": "Nvidia Blackwell Ultra AI Superclusters",
            "source": "Hardware News",
            "summary": "New rack-scale architecture boosts FP4 inference throughput.",
            "route_decision": "SHORT_ONLY"
        }
    ]
    blueprint = build_deep_dive_blueprint(topics, job_id="test_deep_01")

    assert blueprint.job_id == "test_deep_01"
    assert blueprint.video_type == "DEEP_DIVE"
    assert blueprint.aspect_ratio == "16:9"
    assert len(blueprint.slides) >= 6
    assert blueprint.metadata.title != ""
