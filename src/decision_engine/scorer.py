import os
import re
import json
import logging
from typing import Dict, Any, List, Optional
import yaml
from pydantic import BaseModel, Field

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None

from src.db.database import (
    get_unscored_topics,
    update_topic_score,
    get_covered_topics_summary,
    format_covered_digest,
)

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
]


class TopicScoreOutput(BaseModel):
    impact_score: int = Field(..., ge=1, le=10, description="1-10 industry significance, novelty, and audience relevance")
    depth_score: int = Field(..., ge=1, le=10, description="1-10 availability of benchmarks, technical details, or architecture depth")
    reasoning: str = Field(..., description="Brief explanation of the scores assigned")


class BatchTopicScoreItem(BaseModel):
    topic_id: int
    impact_score: int = Field(..., ge=1, le=10)
    depth_score: int = Field(..., ge=1, le=10)
    reasoning: str


class BatchScoreOutput(BaseModel):
    scores: List[BatchTopicScoreItem]


def load_settings(config_path: Optional[str] = None) -> Dict[str, Any]:
    if not config_path:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        config_path = os.path.join(base_dir, "config", "settings.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def calculate_route_decision(impact_score: int, depth_score: int, settings: Dict[str, Any]) -> str:
    rules = settings.get("scoring", {})
    min_impact = rules.get("min_impact_threshold", 7)
    deep_rules = rules.get("deep_dive", {})
    deep_impact = deep_rules.get("min_impact", 8)
    deep_depth = deep_rules.get("min_depth", 8)
    solo_impact = deep_rules.get("solo_impact", 9)

    if impact_score < min_impact:
        return "SKIP"

    if (impact_score >= deep_impact and depth_score >= deep_depth) or (impact_score >= solo_impact):
        return "SHORT_AND_DEEP_DIVE"

    return "SHORT_ONLY"


def fallback_heuristic_score(
    title: str,
    summary: str,
    covered_items: Optional[List[Dict[str, Any]]] = None
) -> TopicScoreOutput:
    """Heuristic scoring used when GEMINI_API_KEY is not set or API fails."""
    if covered_items:
        title_tokens = set(re.findall(r"[a-z0-9]{4,}", title.lower()))
        for item in covered_items:
            cov_tokens = set(re.findall(r"[a-z0-9]{4,}", f"{item.get('title', '')} {item.get('short_summary', '')}".lower()))
            if title_tokens and (len(title_tokens & cov_tokens) / float(len(title_tokens))) >= 0.55:
                return TopicScoreOutput(
                    impact_score=4,
                    depth_score=4,
                    reasoning=f"Already covered recently: {item.get('title', '')[:60]}"
                )

    combined = f"{title} {summary}".lower()

    high_impact_keywords = [
        "breakthrough", "state of the art", "sota", "revolution", "unveils", "releases",
        "gemini", "gpt", "claude", "llama", "deepseek", "frontier", "billion", "nvidia",
        "open source", "autonomous", "superintelligence", "benchmark", "agi"
    ]
    depth_keywords = [
        "benchmark", "architecture", "parameter", "latency", "eval", "dataset", "weights",
        "token", "quantization", "fine-tuning", "rag", "inference", "gpu", "flop", "speedup"
    ]

    impact_matches = sum(1 for kw in high_impact_keywords if kw in combined)
    depth_matches = sum(1 for kw in depth_keywords if kw in combined)

    impact_score = min(10, max(4, 5 + impact_matches))
    depth_score = min(10, max(3, 4 + depth_matches))

    # Boost score if title has major AI release indicators
    if any(k in title.lower() for k in ["releases", "unveils", "introduces", "sota", "llama", "deepseek", "gemini"]):
        impact_score = max(impact_score, 8)
        depth_score = max(depth_score, 8)

    reasoning = f"Heuristic analysis: matched {impact_matches} impact keywords and {depth_matches} technical depth keywords."
    return TopicScoreOutput(impact_score=impact_score, depth_score=depth_score, reasoning=reasoning)


def _get_genai_client(api_key: str) -> Any:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=2))
    )


def score_topic_with_gemini(
    title: str,
    summary: str,
    api_key: str,
    model_name: str = "gemini-3.5-flash-lite",
    fallback_models: Optional[List[str]] = None
) -> TopicScoreOutput:
    if not genai:
        return fallback_heuristic_score(title, summary)

    client = _get_genai_client(api_key)
    prompt = f"""You are an elite editorial director for an autonomous YouTube tech/AI channel.
Evaluate this news story for YouTube video production.

Title: {title}
Summary/Content: {summary[:3000]}

Rate on two dimensions (1 to 10 integer scale):
1. impact_score (1-10): Industry significance, novelty, mainstream curiosity, and audience relevance.
   - 9-10: Huge AI frontier release, major paradigm shift, viral industry shockwave.
   - 7-8: Solid product launch, notable open-source model, meaningful benchmark win, major cyber/policy story.
   - 1-6: Minor update, incremental version bump, niche paper, or link-only metadata without content.

2. depth_score (1-10): Availability of technical depth, benchmarks, architectural details, or multi-angle analysis.
   - 8-10: Detailed technical report, architecture details, benchmarks, reproducible metrics.
   - 5-7: Good news article with concrete details and real-world facts.
   - 1-4: High-level PR fluff, link-only metadata, or speculation.

Provide a 1-sentence reasoning explaining the score.
"""

    candidates = [model_name] + [m for m in (fallback_models or DEFAULT_GEMINI_MODELS) if m != model_name]
    for candidate in candidates:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=TopicScoreOutput,
                    temperature=0.2,
                ),
            )
            data = json.loads(response.text)
            return TopicScoreOutput(**data)
        except Exception as e:
            logger.warning(f"Gemini scoring with {candidate} failed ({e})")

    return fallback_heuristic_score(title, summary)


def score_batch_with_gemini(
    topics: List[Dict[str, Any]],
    api_key: str,
    model_name: str = "gemini-3.5-flash-lite",
    fallback_models: Optional[List[str]] = None,
    covered_digest: str = "None yet."
) -> Dict[int, TopicScoreOutput]:
    """Scores up to ~20 topics in a single Gemini call to stay well within Free Tier RPM."""
    if not genai or not topics:
        return {}

    client = _get_genai_client(api_key)
    items_block = "\n\n".join(
        f"ID: {t['id']}\nSource: {t.get('source', '')}\nTitle: {t['title']}\nExcerpt: {(t.get('summary') or '')[:450]}"
        for t in topics
    )
    prompt = f"""You are an elite editorial director for an autonomous YouTube AI & Tech channel.
Score ALL {len(topics)} stories below for YouTube Shorts (fast viral stories) and Deep-Dives (high-impact + rich technical/industry substance).

ALREADY COVERED RECENTLY (DO NOT REPEAT THE SAME STORY):
{covered_digest}

Rules:
- If a candidate story covers essentially the SAME underlying news event, hearing, or announcement already listed in ALREADY COVERED RECENTLY (unless it is a major brand-new development), assign impact_score <= 5 so it routes to SKIP with reasoning 'Already covered: <short title>'.
- Penalize link-only metadata (like 'Article URL: ... Points: 1') or niche academic micro-papers with impact_score <= 5.
- Reward concrete breaking AI news, cybersecurity incidents, major company moves, funding/chips, and high-curiosity releases with impact_score 7-10.
- Return a JSON object matching the schema with an entry for EVERY topic ID provided.

Stories:
{items_block}
"""

    candidates = [model_name] + [m for m in (fallback_models or DEFAULT_GEMINI_MODELS) if m != model_name]
    for candidate in candidates:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=BatchScoreOutput,
                    temperature=0.2,
                ),
            )
            parsed = BatchScoreOutput(**json.loads(response.text))
            logger.info(f"Batch-scored {len(parsed.scores)}/{len(topics)} topics via {candidate}.")
            return {
                item.topic_id: TopicScoreOutput(
                    impact_score=item.impact_score,
                    depth_score=item.depth_score,
                    reasoning=item.reasoning
                )
                for item in parsed.scores
            }
        except Exception as e:
            logger.warning(f"Gemini batch scoring with {candidate} failed ({e})")

    return {}


def run_scoring(db_path: Optional[str] = None, settings_path: Optional[str] = None) -> int:
    settings = load_settings(settings_path)
    pipe_cfg = settings.get("pipeline", {})
    model_name = pipe_cfg.get("gemini_model", "gemini-3.5-flash-lite")
    fallback_models = pipe_cfg.get("gemini_fallback_models", DEFAULT_GEMINI_MODELS)
    api_key = os.getenv("GEMINI_API_KEY")

    unscored = get_unscored_topics(limit=50, db_path=db_path)
    if not unscored:
        logger.info("No unscored topics found in database.")
        return 0

    covered_items = get_covered_topics_summary(hours=72, db_path=db_path)
    covered_digest = format_covered_digest(covered_items)
    if covered_items:
        logger.info("Using Already-Covered Summary for editorial rating:\n" + covered_digest)

    logger.info(f"Scoring {len(unscored)} topics using {'Gemini Batch API' if api_key else 'Heuristic Scorer (no API key)'}...")
    scored_count = 0

    batch_results: Dict[int, TopicScoreOutput] = {}
    if api_key:
        batch_size = 15
        for i in range(0, len(unscored), batch_size):
            chunk = unscored[i:i + batch_size]
            batch_results.update(
                score_batch_with_gemini(
                    chunk,
                    api_key=api_key,
                    model_name=model_name,
                    fallback_models=fallback_models,
                    covered_digest=covered_digest
                )
            )

    for topic in unscored:
        tid = topic["id"]
        score_res = batch_results.get(tid)
        if score_res is None:
            score_res = fallback_heuristic_score(topic["title"], topic.get("summary") or "", covered_items=covered_items)

        decision = calculate_route_decision(score_res.impact_score, score_res.depth_score, settings)
        update_topic_score(
            topic_id=tid,
            impact_score=score_res.impact_score,
            depth_score=score_res.depth_score,
            route_decision=decision,
            reasoning=score_res.reasoning,
            db_path=db_path
        )
        scored_count += 1
        logger.info(f"Scored [{tid}] Impact: {score_res.impact_score}/10, Depth: {score_res.depth_score}/10 -> {decision}")

    return scored_count
