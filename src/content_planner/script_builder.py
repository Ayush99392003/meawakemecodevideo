import os
import re
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import yaml

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None

from src.media_engine.interface import MediaBlueprint, SlideBlueprint, BlueprintMetadata

logger = logging.getLogger(__name__)


def _load_blueprint_settings(config_path: Optional[str] = None) -> Dict[str, Any]:
    if not config_path:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        config_path = os.path.join(base_dir, "config", "settings.yaml")
    if not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _extract_key_sentences(summary: str, limit: int = 4) -> List[str]:
    clean = re.sub(r"\s+", " ", (summary or "")).strip()
    if not clean:
        return []
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if len(s.strip()) > 20]
    if not parts:
        words = clean.split()
        return [" ".join(words[i:i + 14]) for i in range(0, min(len(words), limit * 14), 14) if words[i:i + 14]]
    return [p[:130] + ("..." if len(p) > 130 else "") for p in parts[:limit]]


def _extract_highlight_stat(title: str, summary: str) -> str:
    combined = f"{title} {summary}"
    patterns = [
        r"\$\d+(?:\.\d+)?\s?(?:[BMK]|billion|million)",
        r"\d+(?:\.\d+)?x\s?(?:faster|speedup|cheaper|more)?",
        r"\d+(?:\.\d+)?%",
        r"\d+(?:\.\d+)?\s?(?:B|M|K)\s?(?:params|parameters|tokens|context)",
        r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+20\d\d",
    ]
    for pat in patterns:
        match = re.search(pat, combined, flags=re.IGNORECASE)
        if match:
            val = match.group(0).strip().upper()
            # Shorten full month names cleanly for big display cards
            val = re.sub(r"JANUARY", "JAN", val)
            val = re.sub(r"FEBRUARY", "FEB", val)
            val = re.sub(r"SEPTEMBER", "SEP", val)
            val = re.sub(r"OCTOBER", "OCT", val)
            val = re.sub(r"NOVEMBER", "NOV", val)
            val = re.sub(r"DECEMBER", "DEC", val)
            return val[:16]
    return "HIGH IMPACT"


def _analyze_story_beats(title: str, summary: str) -> Dict[str, Any]:
    """
    Extracts a natural storytelling arc from any news item without LLM calls:
    1. What happened
    2. Why it happened (because of this and this)
    3. Tension / Debate (two sides)
    4. Now what will happen next
    """
    clean_title = title.replace('"', '').strip()
    sentences = _extract_key_sentences(summary, limit=4)
    stat_val = _extract_highlight_stat(clean_title, summary)
    combined_lower = f"{clean_title} {summary}".lower()

    # Beat 1: What happened
    what_happened = sentences[0] if sentences else clean_title

    # Beat 2: Why it happened (extract clauses or secondary sentences)
    reasons: List[str] = []
    # Split long sentences around ", while " or " to focus on " or " because "
    for s in sentences:
        sub_clauses = re.split(r",\s+while\s+|\s+because\s+", s, flags=re.IGNORECASE)
        for c in sub_clauses:
            c = c.strip(" .")
            if len(c) > 20 and c not in reasons:
                reasons.append(c)

    if len(reasons) < 2:
        reasons = sentences if len(sentences) >= 2 else [
            what_happened,
            "Growing pressure around real-world reliability and safety",
            "Rapid shifts across next-generation AI deployment"
        ]

    # Extract quoted claim if any (e.g. "trained to sabotage work")
    quoted = re.findall(r'"([^"]{6,60})"', summary)
    quote_snippet = quoted[0] if quoted else None

    # Beat 3: Debate / Comparison sides
    if any(k in combined_lower for k in ["delay", "safety", "rogue", "sabotage", "pushing back", "risk", "eval"]):
        left_title = "THE CONCERN"
        left_pts = [
            f'"{quote_snippet}"' if quote_snippet else "Agents could go rogue under pressure",
            "Users question hidden model behavior"
        ]
        right_title = "THE RESPONSE"
        right_pts = [
            f"Release moved to {stat_val}" if "202" in stat_val else "Extra safety testing before launch",
            "New anti-rogue agent evaluations"
        ]
        whats_next = [
            f"Launch countdown shifts toward {stat_val}" if "202" in stat_val else "Stricter pre-release safety gates",
            "Agent alignment tests become industry standard",
            "Rivals face pressure to prove agents won't go rogue"
        ]
        next_narration = (
            f"So what happens now? Until {stat_val}, all eyes are on whether these new rogue-agent tests "
            "actually stop risky behavior before the model ships, and whether rival labs slow down to do the same."
            if "202" in stat_val else
            "So what happens now? Expect stricter safety gates, louder scrutiny on autonomous agents, and a big test of trust across the industry."
        )
    elif any(k in combined_lower for k in ["cyber", "attack", "hack", "vulnerability", "exploit", "breach"]):
        left_title = "THE THREAT"
        left_pts = ["Autonomous exploit discovery", "Faster attack chains at scale"]
        right_title = "THE DEFENSE"
        right_pts = ["Real-time automated patching", "Continuous AI red-teaming"]
        whats_next = [
            "Security teams must automate defense loops",
            "Zero-day response times shrink from days to seconds",
            "Expect tighter guardrails on autonomous coding agents"
        ]
        next_narration = "Now what will happen? Defenders can no longer rely on manual patching when AI attacks move at machine speed."
    elif any(k in combined_lower for k in ["raises", "funding", "million", "billion", "market", "stock"]):
        left_title = "BEFORE"
        left_pts = ["Manual research & slow trades", "Fragmented market signals"]
        right_title = "WITH AI AGENTS"
        right_pts = [f"Backed by {stat_val} capital", "Automated portfolio execution"]
        whats_next = [
            "More capital floods into autonomous agent startups",
            "Faster competition among consumer AI tools",
            "Watch for real performance versus hype in coming quarters"
        ]
        next_narration = "So what happens next? With fresh capital pouring in, expect fierce competition and real-world accuracy tests right around the corner."
    else:
        left_title = "OLD APPROACH"
        left_pts = ["Higher manual overhead", "Slower iteration loops"]
        right_title = "NEW UPDATE"
        right_pts = ["Faster automated execution", "Stronger real-world reliability"]
        whats_next = [
            "Developers adopt new workflows quickly",
            "Benchmarks shift toward real-world agent tasks",
            "More updates expected across competing platforms"
        ]
        next_narration = "Now what happens next? Expect developers to test these claims immediately as competition heats up across the ecosystem."

    return {
        "clean_title": clean_title,
        "headline": clean_title if len(clean_title) <= 56 else clean_title[:53] + "...",
        "what_happened": what_happened,
        "reasons": reasons[:3],
        "stat_val": stat_val,
        "quote_snippet": quote_snippet,
        "left_title": left_title,
        "left_pts": left_pts,
        "right_title": right_title,
        "right_pts": right_pts,
        "whats_next": whats_next,
        "next_narration": next_narration,
    }


def generate_short_blueprint_heuristic(topic: Dict[str, Any], job_id: str) -> MediaBlueprint:
    title = topic["title"]
    summary = topic.get("summary") or "A major technology update has just been announced."
    beats = _analyze_story_beats(title, summary)
    reasons = beats["reasons"]
    stat_val = beats["stat_val"]

    reason_1 = reasons[0] if len(reasons) > 0 else beats["what_happened"]
    reason_2 = reasons[1] if len(reasons) > 1 else "New testing and safety pressures triggered this shift."

    slides = [
        SlideBlueprint(
            slide_number=1,
            layout_type="title_hook",
            heading=beats["headline"],
            body_points=[
                beats["what_happened"][:95],
                f"Source: {topic.get('source', 'Tech Dispatch')}"
            ],
            highlight_value="WHAT HAPPENED",
            voice_tone="excited",
            narration_text=f"Wait! Did you see what just happened? {beats['what_happened']}"
        ),
        SlideBlueprint(
            slide_number=2,
            layout_type="bullet_list",
            heading="Why? Because of This...",
            body_points=reasons[:3],
            highlight_value=None,
            voice_tone="serious",
            narration_text=f"Why did this happen? Because of two huge reasons. First, {reason_1}. And second, {reason_2}."
        ),
        SlideBlueprint(
            slide_number=3,
            layout_type="metric_highlight",
            heading="The Turning Point",
            body_points=[
                f'Controversy: "{beats["quote_snippet"]}"' if beats["quote_snippet"] else reason_2[:95],
                "Testing how autonomous AI behaves under pressure"
            ],
            highlight_value=stat_val,
            voice_tone="excited",
            narration_text=(
                f"The headline marker here is {stat_val}! Especially with user claims about {beats['quote_snippet']}."
                if beats["quote_snippet"] else
                f"The headline signal right now is {stat_val}! That changes the timeline for everyone watching."
            )
        ),
        SlideBlueprint(
            slide_number=4,
            layout_type="comparison",
            heading="Two Sides of the Story",
            body_points=[],
            comparison_left_title=beats["left_title"],
            comparison_left_points=beats["left_pts"],
            comparison_right_title=beats["right_title"],
            comparison_right_points=beats["right_pts"],
            voice_tone="serious",
            narration_text=f"Here is the clash. On one side, {beats['left_pts'][0]}. On the other side, {beats['right_pts'][0]}."
        ),
        SlideBlueprint(
            slide_number=5,
            layout_type="bullet_list",
            heading="Now What Will Happen?",
            body_points=beats["whats_next"],
            highlight_value="WHAT'S NEXT",
            voice_tone="curious",
            narration_text=beats["next_narration"] + " What do you think? Tell us below and subscribe!"
        )
    ]

    metadata = BlueprintMetadata(
        title=f"{beats['clean_title'][:80]} #Shorts",
        description=f"{beats['clean_title']}\n\n{summary[:500]}\n\n#AI #TechNews #Shorts #ArtificialIntelligence",
        tags=["AI", "TechNews", "ArtificialIntelligence", "MachineLearning", "Shorts"],
        thumbnail_headline=beats["headline"][:38],
        thumbnail_prompt="glowing cyan robotic neural core, hyper-futuristic high tech laboratory, cinematic, dark ambient lighting"
    )

    return MediaBlueprint(
        job_id=job_id,
        video_type="SHORT",
        aspect_ratio="9:16",
        metadata=metadata,
        slides=slides
    )


DEFAULT_GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
]


def _get_genai_client(api_key: str) -> Any:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=2))
    )


def generate_short_blueprint_gemini(
    topic: Dict[str, Any],
    job_id: str,
    api_key: str,
    model_name: str = "gemini-3.5-flash-lite",
    fallback_models: Optional[List[str]] = None
) -> MediaBlueprint:
    if not genai:
        return generate_short_blueprint_heuristic(topic, job_id)

    client = _get_genai_client(api_key)
    prompt = f"""You are the head creative director of a top-tier viral YouTube Shorts channel focused on cutting-edge AI and tech breakthroughs.
Generate a high-converting, conversational YouTube Short blueprint (format 9:16) using a clear cause-and-effect arc ("What happened -> Because of this -> Key signal -> Two sides -> Now what happens next?"):

Topic Title: {topic['title']}
Source: {topic.get('source', '')}
Scraped Content: {topic.get('summary', '')[:2500]}

Guidelines:
- Create exactly 5 slides designed for ~45-55 seconds total at 1.25x speaking speed.
- Slide 1: "title_hook" (what happened, punchy hook question or reveal, voice_tone="excited").
- Slide 2: "bullet_list" (why it happened — 2 to 3 crisp, readable bullets max 12 words each, voice_tone="serious").
- Slide 3: "metric_highlight" (1 key stat/date/number in highlight_value, max 14 chars, voice_tone="excited").
- Slide 4: "comparison" (two sides: comparison_left_title/points vs comparison_right_title/points, voice_tone="serious").
- Slide 5: "bullet_list" ("Now What Will Happen?" — 2 to 3 forward-looking bullets + question CTA, voice_tone="curious").
- narration_text must sound lively and conversational (short sentences with ? and ! for high/low vocal inflection, NOT flat reading, max ~25 words per slide).
- Never include raw URLs, HTML artifacts, or "Click here" boilerplate in headings or bullets.
"""

    candidates = [model_name] + [m for m in (fallback_models or DEFAULT_GEMINI_MODELS) if m != model_name]
    for candidate in candidates:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=MediaBlueprint,
                    temperature=0.35,
                )
            )
            data = json.loads(response.text)
            data["job_id"] = job_id
            data["video_type"] = "SHORT"
            data["aspect_ratio"] = "9:16"
            return MediaBlueprint(**data)
        except Exception as e:
            logger.warning(f"Gemini Short Blueprint with {candidate} failed ({e})")

    return generate_short_blueprint_heuristic(topic, job_id)


def generate_deep_dive_blueprint_gemini(
    topics: List[Dict[str, Any]],
    job_id: str,
    api_key: str,
    model_name: str = "gemini-3.5-flash-lite",
    fallback_models: Optional[List[str]] = None
) -> Optional[MediaBlueprint]:
    if not genai or not topics:
        return None

    client = _get_genai_client(api_key)
    top_topics = topics[:5]
    stories_block = "\n\n".join(
        f"Story {i}: {t['title']} ({t.get('source', '')})\nExcerpt: {(t.get('summary') or '')[:900]}"
        for i, t in enumerate(top_topics, 1)
    )
    prompt = f"""You are the head creative director of an engaging AI & Tech YouTube channel.
Turn these scraped news stories into a cohesive 16:9 Deep-Dive explainer video using the storytelling arc:
"What happened -> Why it happened (because of this and this) -> Key Signal -> Two Sides / Debate -> Rapid Updates -> Now what will happen?"

Stories:
{stories_block}

Guidelines:
- Create 6 to 8 slides total.
- layout_type MUST be one of: "title_hook", "bullet_list", "metric_highlight", "comparison".
- voice_tone per slide MUST be one of: "excited", "serious", "curious", "balanced".
- Keep bullet points crisp (<= 14 words each, max 4 bullets per slide) and clean of website/footer noise.
- Include at least one "comparison" slide (2 sides) and one "bullet_list" titled "Industry Briefs" summarizing extra updates if there are >= 3 stories.
- narration_text should be natural, energetic spoken English with ? and ! for high/low vocal variety.
"""

    candidates = [model_name] + [m for m in (fallback_models or DEFAULT_GEMINI_MODELS) if m != model_name]
    for candidate in candidates:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=MediaBlueprint,
                    temperature=0.35,
                )
            )
            data = json.loads(response.text)
            data["job_id"] = job_id
            data["video_type"] = "DEEP_DIVE"
            data["aspect_ratio"] = "16:9"
            return MediaBlueprint(**data)
        except Exception as e:
            logger.warning(f"Gemini Deep-Dive Blueprint with {candidate} failed ({e})")

    return None


def build_short_blueprint(topic: Dict[str, Any], job_id: Optional[str] = None) -> MediaBlueprint:
    now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    jid = job_id or f"short_{now_str}_{topic.get('id', 0)}"
    settings = _load_blueprint_settings()
    pipeline_cfg = settings.get("pipeline", {})
    use_llm = pipeline_cfg.get("use_llm_for_blueprints", False)
    model_name = pipeline_cfg.get("gemini_model", "gemini-3.5-flash-lite")
    fallback_models = pipeline_cfg.get("gemini_fallback_models", DEFAULT_GEMINI_MODELS)
    api_key = os.getenv("GEMINI_API_KEY")

    if use_llm and api_key:
        return generate_short_blueprint_gemini(topic, jid, api_key, model_name=model_name, fallback_models=fallback_models)
    return generate_short_blueprint_heuristic(topic, jid)


def build_deep_dive_blueprint(topics: List[Dict[str, Any]], job_id: Optional[str] = None) -> MediaBlueprint:
    now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    jid = job_id or f"deepdive_{now_str}"

    if topics:
        settings = _load_blueprint_settings()
        pipeline_cfg = settings.get("pipeline", {})
        use_llm = pipeline_cfg.get("use_llm_for_blueprints", False)
        model_name = pipeline_cfg.get("gemini_model", "gemini-3.5-flash-lite")
        fallback_models = pipeline_cfg.get("gemini_fallback_models", DEFAULT_GEMINI_MODELS)
        api_key = os.getenv("GEMINI_API_KEY")
        if use_llm and api_key:
            llm_bp = generate_deep_dive_blueprint_gemini(topics, jid, api_key, model_name=model_name, fallback_models=fallback_models)
            if llm_bp is not None:
                return llm_bp

    if not topics:
        return MediaBlueprint(
            job_id=jid,
            video_type="DEEP_DIVE",
            aspect_ratio="16:9",
            metadata=BlueprintMetadata(
                title="AI Weekly Deep Dive & Architecture Review",
                description="Comprehensive weekly AI technical intelligence.",
                tags=["AI", "DeepLearning", "TechReview"],
                thumbnail_headline="AI ARCHITECTURE DEEP DIVE",
                thumbnail_prompt="futuristic supercomputer cluster room glowing cyan and orange"
            ),
            slides=[
                SlideBlueprint(
                    slide_number=1,
                    layout_type="title_hook",
                    heading="AI Industry Technical Intelligence",
                    body_points=["Comprehensive Multi-Day Analysis"],
                    voice_tone="excited",
                    narration_text="Welcome back! Let's break down the biggest shifts happening across artificial intelligence."
                )
            ]
        )

    main_features = [t for t in topics if t.get("route_decision") == "SHORT_AND_DEEP_DIVE"]
    if not main_features:
        main_features = topics[:2]
    recap_topics = [t for t in topics if t not in main_features][:4]

    slides: List[SlideBlueprint] = []
    slide_num = 1

    lead_topic = main_features[0]
    lead_beats = _analyze_story_beats(lead_topic["title"], lead_topic.get("summary", ""))

    # Intro slide: What Happened?
    slides.append(SlideBlueprint(
        slide_number=slide_num,
        layout_type="title_hook",
        heading=lead_beats["headline"],
        body_points=[
            lead_beats["what_happened"][:100],
            f"Full Breakdown: Why it happened & what comes next" if not recap_topics else f"Plus {len(recap_topics)} Rapid Updates"
        ],
        highlight_value="DEEP DIVE",
        voice_tone="excited",
        narration_text=f"Big shakeup in AI right now! {lead_beats['what_happened']} Today, we break down exactly why this happened, what is really going on behind the scenes, and what happens next."
    ))
    slide_num += 1

    # Build storytelling chapters for main features
    for idx, topic in enumerate(main_features[:3], 1):
        beats = _analyze_story_beats(topic["title"], topic.get("summary", ""))
        reasons = beats["reasons"]
        r1 = reasons[0] if len(reasons) > 0 else beats["what_happened"]
        r2 = reasons[1] if len(reasons) > 1 else "Urgent safety and engineering trade-offs."

        if len(main_features) > 1:
            slides.append(SlideBlueprint(
                slide_number=slide_num,
                layout_type="title_hook",
                heading=f"Part {idx}: {beats['headline'][:46]}",
                body_points=[
                    f"Source: {topic.get('source', 'Tech Analysis')}",
                    beats["what_happened"][:95]
                ],
                highlight_value=f"STORY {idx}",
                voice_tone="excited",
                narration_text=f"Let's jump into story number {idx}! {beats['what_happened']}"
            ))
            slide_num += 1

        slides.append(SlideBlueprint(
            slide_number=slide_num,
            layout_type="bullet_list",
            heading="Why Did This Happen?",
            body_points=reasons,
            voice_tone="serious",
            narration_text=f"So why did this happen? Because of multiple colliding pressures. First, {r1}. On top of that, {r2}."
        ))
        slide_num += 1

        slides.append(SlideBlueprint(
            slide_number=slide_num,
            layout_type="metric_highlight",
            heading="The Key Signal",
            body_points=[
                f'User Claim: "{beats["quote_snippet"]}"' if beats["quote_snippet"] else r2[:95],
                f"Reported via {topic.get('source', 'Industry Analysis')}"
            ],
            highlight_value=beats["stat_val"],
            voice_tone="excited",
            narration_text=f"Look closely at {beats['stat_val']}! That single signal tells you how serious this moment really is."
        ))
        slide_num += 1

        slides.append(SlideBlueprint(
            slide_number=slide_num,
            layout_type="comparison",
            heading="The Core Clash: Two Sides",
            comparison_left_title=beats["left_title"],
            comparison_left_points=beats["left_pts"],
            comparison_right_title=beats["right_title"],
            comparison_right_points=beats["right_pts"],
            voice_tone="serious",
            narration_text=f"Look at the tension between both sides. On the left, {beats['left_pts'][0]}. On the right, {beats['right_pts'][0]}."
        ))
        slide_num += 1

        slides.append(SlideBlueprint(
            slide_number=slide_num,
            layout_type="bullet_list",
            heading="Now What Will Happen?",
            body_points=beats["whats_next"],
            voice_tone="curious",
            narration_text=beats["next_narration"]
        ))
        slide_num += 1

    # Quick updates recap section (multi-stickman roundtable!)
    if recap_topics:
        slides.append(SlideBlueprint(
            slide_number=slide_num,
            layout_type="title_hook",
            heading="Rapid Intelligence Roundup",
            body_points=["More big updates across the ecosystem right now"],
            highlight_value="QUICK UPDATES",
            voice_tone="excited",
            narration_text="Before we wrap up, what else just moved across the AI landscape? Here are the rapid highlights!"
        ))
        slide_num += 1

        recap_bullets = [f"{rt['title'][:75]}" for rt in recap_topics]
        slides.append(SlideBlueprint(
            slide_number=slide_num,
            layout_type="bullet_list",
            heading="Industry Briefs",
            body_points=recap_bullets,
            voice_tone="balanced",
            narration_text="From new open-source drops to agent tooling shifts, competition is accelerating across every layer."
        ))
        slide_num += 1

    # Conclusion & Outro
    slides.append(SlideBlueprint(
        slide_number=slide_num,
        layout_type="title_hook",
        heading="Final Verdict — What Do You Think?",
        body_points=[
            "Did they make the right call slowing down for safety?",
            "Subscribe for weekly deep-dives & daily AI Shorts"
        ],
        highlight_value="YOUR TAKE",
        voice_tone="curious",
        narration_text="So what is your take on all of this? Drop your thoughts in the comments, and subscribe so you never miss the next breakdown!"
    ))

    metadata = BlueprintMetadata(
        title=f"Deep-Dive: {lead_beats['clean_title'][:65]}",
        description=f"{lead_beats['clean_title']}\n\n{lead_topic.get('summary', '')[:600]}\n\n#ArtificialIntelligence #MachineLearning #TechReview #AIResearch",
        tags=["ArtificialIntelligence", "MachineLearning", "DeepLearning", "TechAnalysis", "AIResearch"],
        thumbnail_headline=lead_beats["headline"][:38],
        thumbnail_prompt="giant futuristic neural network core glowing cyan and amber in a dark cybernetic data center, 8k resolution, cinematic lighting"
    )

    return MediaBlueprint(
        job_id=jid,
        video_type="DEEP_DIVE",
        aspect_ratio="16:9",
        metadata=metadata,
        slides=slides
    )
