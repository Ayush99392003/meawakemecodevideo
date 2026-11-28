import hashlib
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any


ColorRGB = Tuple[int, int, int]


@dataclass
class StickmanActor:
    name: str
    color: ColorRGB
    pose: str = "explain"        # wave, explain, point_up, celebrate, think, argue_left, argue_right, type_laptop, shield_up, megaphone
    accessory: str = "none"      # none, glasses, visor, antenna, headphones, cap, hoodie
    prop: str = "none"           # none, megaphone, laptop, shield, whiteboard, chart, server_rack, chip, lightbulb
    facing: str = "right"        # left, right, front
    speech_bubble: Optional[str] = None
    scale: float = 1.0


@dataclass
class SceneCast:
    category: str
    stage_theme: str             # neural_grid, cyber_red, market_gold, lab_teal, server_emerald
    accent_color: ColorRGB
    actors: List[StickmanActor] = field(default_factory=list)


# Distinct high-contrast colors on dark #090D16 background
COLORS: Dict[str, ColorRGB] = {
    "cyan": (56, 189, 248),
    "amber": (245, 158, 11),
    "violet": (167, 139, 250),
    "crimson": (244, 63, 94),
    "cobalt": (59, 130, 246),
    "emerald": (52, 211, 153),
    "teal": (45, 212, 191),
    "coral": (251, 113, 133),
    "gold": (250, 204, 21),
    "white": (241, 245, 249),
}


CATEGORY_PROFILES: Dict[str, Dict[str, Any]] = {
    "cybersecurity": {
        "keywords": ["cyber", "attack", "hack", "vulnerability", "exploit", "security", "breach", "malware", "safety", "zero-day", "phishing"],
        "stage_theme": "cyber_red",
        "accent": COLORS["crimson"],
        "lead": ("DEFENDER", COLORS["cobalt"], "shield"),
        "partner": ("ALERT BOT", COLORS["crimson"], "laptop"),
        "accessories": ["visor", "hoodie", "glasses"],
    },
    "funding_market": {
        "keywords": ["raises", "funding", "million", "billion", "stock", "market", "startup", "ipo", "valuation", "revenue", "invest", "acquisition"],
        "stage_theme": "market_gold",
        "accent": COLORS["amber"],
        "lead": ("FOUNDER", COLORS["amber"], "chart"),
        "partner": ("ANALYST", COLORS["cyan"], "laptop"),
        "accessories": ["glasses", "cap", "none"],
    },
    "research_papers": {
        "keywords": ["arxiv", "paper", "benchmark", "sota", "eval", "verified", "theorem", "proof", "training", "dataset", "study", "research"],
        "stage_theme": "lab_teal",
        "accent": COLORS["teal"],
        "lead": ("RESEARCHER", COLORS["teal"], "whiteboard"),
        "partner": ("REVIEWER", COLORS["gold"], "lightbulb"),
        "accessories": ["glasses", "headphones", "none"],
    },
    "hardware_devtools": {
        "keywords": ["gpu", "nvidia", "chip", "hardware", "postgres", "database", "ide", "compiler", "rust", "kernel", "android", "device", "robot", "server"],
        "stage_theme": "server_emerald",
        "accent": COLORS["emerald"],
        "lead": ("ENGINEER", COLORS["emerald"], "server_rack"),
        "partner": ("ARCHITECT", COLORS["cyan"], "chip"),
        "accessories": ["headphones", "cap", "glasses"],
    },
    "ai_agents": {
        "keywords": ["ai", "llm", "agent", "gpt", "gemini", "claude", "llama", "deepseek", "model", "neural", "multimodal", "autonomous", "openai"],
        "stage_theme": "neural_grid",
        "accent": COLORS["cyan"],
        "lead": ("HOST", COLORS["cyan"], "megaphone"),
        "partner": ("AI AGENT", COLORS["violet"], "chip"),
        "accessories": ["visor", "antenna", "headphones"],
    },
}


def _deterministic_seed(text: str) -> int:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def detect_news_category(text: str) -> str:
    lowered = text.lower()
    best_cat = "ai_agents"
    best_hits = 0
    for cat, profile in CATEGORY_PROFILES.items():
        hits = sum(1 for kw in profile["keywords"] if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


def build_scene_cast(
    slide_data: Dict[str, Any],
    story_context: str = "",
    slide_index: int = 1,
    total_slides: int = 5,
    video_type: str = "SHORT",
) -> SceneCast:
    """
    Deterministically builds a multi-color stickman cast and scenario
    tailored to the news category, slide layout, and unique story hash.
    Requires zero LLM calls.
    """
    heading = str(slide_data.get("heading", ""))
    body_points = slide_data.get("body_points") or []
    narration = str(slide_data.get("narration_text", ""))
    layout_type = str(slide_data.get("layout_type", "bullet_list"))
    highlight_value = slide_data.get("highlight_value")

    combined_text = f"{story_context} {heading} {' '.join(body_points)} {narration}"
    category = detect_news_category(combined_text)
    profile = CATEGORY_PROFILES[category]

    seed = _deterministic_seed(f"{story_context}_{slide_index}")
    lead_name, lead_color, lead_prop = profile["lead"]
    partner_name, partner_color, partner_prop = profile["partner"]
    acc_choices = profile["accessories"]

    # Vary accessory subtly per story so different news looks visually unique
    lead_acc = acc_choices[seed % len(acc_choices)]
    partner_acc = acc_choices[(seed + 1) % len(acc_choices)]

    # Rotating extra colors for 3+ stickman roundtable / crowd scenes
    extra_palette = [
        ("DEV", COLORS["emerald"], "headphones"),
        ("ANALYST", COLORS["amber"], "glasses"),
        ("AGENT", COLORS["violet"], "antenna"),
        ("HOST", COLORS["cyan"], "none"),
    ]

    actors: List[StickmanActor] = []

    if layout_type == "comparison":
        left_label = str(slide_data.get("comparison_left_title") or "OLD WAY")[:12].upper()
        right_label = str(slide_data.get("comparison_right_title") or "NEW WAY")[:12].upper()
        actors = [
            StickmanActor(
                name=left_label,
                color=COLORS["coral"],
                pose="argue_right",
                accessory="glasses" if seed % 2 == 0 else "none",
                prop="none",
                facing="right",
                speech_bubble="LEGACY"
            ),
            StickmanActor(
                name=right_label,
                color=lead_color if lead_color != COLORS["coral"] else COLORS["cyan"],
                pose="argue_left",
                accessory=lead_acc,
                prop=partner_prop if partner_prop not in ("none", "laptop") else "lightbulb",
                facing="left",
                speech_bubble="UPGRADE!"
            ),
        ]

    elif layout_type == "metric_highlight":
        stat_tag = str(highlight_value or "BOOM!")[:12]
        actors = [
            StickmanActor(
                name=lead_name,
                color=lead_color,
                pose="celebrate",
                accessory=lead_acc,
                prop="chart" if category == "funding_market" else "none",
                facing="front",
                speech_bubble=stat_tag
            ),
            StickmanActor(
                name=partner_name,
                color=partner_color,
                pose="point_up",
                accessory=partner_acc,
                prop="lightbulb",
                facing="left",
                scale=0.92
            ),
        ]

    elif layout_type == "title_hook":
        is_outro = slide_index == total_slides and total_slides > 1
        if is_outro:
            actors = [
                StickmanActor(
                    name="HOST",
                    color=COLORS["cyan"],
                    pose="wave",
                    accessory=lead_acc,
                    prop="none",
                    facing="front",
                    speech_bubble="FOLLOW!"
                ),
                StickmanActor(
                    name=lead_name if lead_name != "HOST" else partner_name,
                    color=partner_color,
                    pose="celebrate",
                    accessory=partner_acc,
                    prop="lightbulb",
                    facing="left",
                    scale=0.95
                ),
            ]
        else:
            hook_bubble = "ALERT!" if category == "cybersecurity" else ("BREAKING!" if slide_index == 1 else "NEXT UP")
            lead_pose = "megaphone" if category != "cybersecurity" else "shield_up"
            actors = [
                StickmanActor(
                    name=lead_name,
                    color=lead_color,
                    pose=lead_pose,
                    accessory=lead_acc,
                    prop="megaphone" if lead_pose == "megaphone" else "shield",
                    facing="right",
                    speech_bubble=hook_bubble
                ),
            ]
            # Add a second reactive stickman on opening hooks or deep dives
            if slide_index == 1 or video_type == "DEEP_DIVE":
                actors.append(
                    StickmanActor(
                        name=partner_name,
                        color=partner_color,
                        pose="think" if category == "research_papers" else "wave",
                        accessory=partner_acc,
                        prop=partner_prop,
                        facing="left",
                        scale=0.94
                    )
                )

    else:
        # bullet_list: check if it's a multi-topic roundup/brief -> show 3 stickmen!
        is_roundup = any(k in heading.lower() for k in ["roundup", "brief", "updates", "recap"]) or len(body_points) >= 4
        if is_roundup:
            for i in range(3):
                r_name, r_color, r_acc = extra_palette[(seed + i) % len(extra_palette)]
                actors.append(
                    StickmanActor(
                        name=r_name,
                        color=r_color,
                        pose=["explain", "point_up", "type_laptop"][i % 3],
                        accessory=r_acc,
                        prop="laptop" if i == 2 else "none",
                        facing="right" if i == 0 else ("left" if i == 2 else "front"),
                        scale=0.90,
                        speech_bubble="NEW" if i == 1 else None
                    )
                )
        else:
            # Standard presenter + optional co-host/bot working on laptop
            actors = [
                StickmanActor(
                    name=lead_name,
                    color=lead_color,
                    pose="explain",
                    accessory=lead_acc,
                    prop=lead_prop if lead_prop != "megaphone" else "whiteboard",
                    facing="right",
                ),
            ]
            if seed % 2 == 0 or video_type == "DEEP_DIVE":
                actors.append(
                    StickmanActor(
                        name=partner_name,
                        color=partner_color,
                        pose="type_laptop" if category in ("hardware_devtools", "ai_agents", "cybersecurity") else "point_up",
                        accessory=partner_acc,
                        prop="laptop",
                        facing="left",
                        scale=0.92
                    )
                )

    return SceneCast(
        category=category,
        stage_theme=profile["stage_theme"],
        accent_color=profile["accent"],
        actors=actors,
    )
