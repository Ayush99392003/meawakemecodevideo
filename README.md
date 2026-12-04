# Autonomous YouTube Content Agent

An enterprise-grade, zero-cost autonomous YouTube channel backend, decision-making engine, scheduling system, and publishing pipeline.

The agent monitors real-time AI research and industry news across RSS feeds and technical blogs, scores stories using a Gemini LLM editorial classifier, compiles structured slide and narration blueprints, renders high-resolution video frames (9:16 Shorts & 16:9 Long-Form) with Edge-TTS neural narration and synchronized subtitles, and uploads directly to YouTube via headless OAuth2 with state persistence in SQLite.

---

## 1. System Architecture

```
youtube-autonomous-agent/
├── .github/
│   └── workflows/
│       └── agent_pipeline.yml      # Automated cron runner (8-hour & 3-day schedules)
├── config/
│   ├── sources.yaml                # Monitored RSS feeds, blogs, and topic keywords
│   └── settings.yaml               # Scoring thresholds, upload defaults, privacy mode
├── data/
│   └── state.db                    # SQLite database (persisted across cloud runs)
├── output/                         # Local render outputs & MediaBlueprint JSON archives
├── src/
│   ├── db/
│   │   └── database.py             # SQLite connection, schema init, CRUD helpers
│   ├── ingestion/
│   │   └── scraper.py              # Fetches, cleans, and deduplicates news items
│   ├── decision_engine/
│   │   └── scorer.py               # Gemini editorial classifier (Short vs. Deep-Dive vs. Skip)
│   ├── content_planner/
│   │   └── script_builder.py       # Generates structured JSON slide & narration blueprints
│   ├── media_engine/               # Modular media generation engine
│   │   ├── interface.py            # Strict abstract base class & data contracts
│   │   ├── pipeline.py             # Main MediaEngine orchestrator
│   │   ├── tts_generator.py        # edge-tts neural voiceover & synced SRT generation
│   │   ├── slide_renderer.py       # Jinja2 + Playwright 1080x1920 & 1920x1080 renderer
│   │   ├── thumbnail_generator.py  # Pollinations Flux AI artwork + Playwright overlay
│   │   ├── video_assembler.py      # FFmpeg Ken Burns zoom, subtitles burn, and audio mix
│   │   ├── assets/                 # Ambient background audio loop
│   │   └── templates/              # High-tech dark theme Tailwind HTML layouts
│   └── publisher/
│       └── youtube_uploader.py     # Headless YouTube Data API v3 uploader
├── tests/                          # Full pytest test suite
├── main.py                         # CLI orchestrator (--mode daily_shorts | deep_dive)
├── requirements.txt
└── .env.example
```

---

## 2. Zero-Cost Technology Stack

| Layer | Selected Tool / API | Role |
| :--- | :--- | :--- |
| **Ingestion** | `feedparser` + `trafilatura` + BeautifulSoup | Free RSS feed monitoring, article deduplication, and full text extraction. |
| **Editorial LLM** | Google Gemini API (AI Studio Free Tier) | Runs editorial scoring (`scorer.py`) and slide blueprint generation (`script_builder.py`). |
| **Voiceover & Captions** | `edge-tts` (Microsoft Neural TTS) | Produces natural voiceover (`en-US-AndrewNeural`) and synchronized `.srt` subtitles per slide. |
| **Slide Designer** | Jinja2 + Tailwind HTML + Playwright | Headless Chromium rendering of crisp 1080x1920 (Shorts) and 1920x1080 (Long-Form) PNG slides. |
| **Thumbnails** | Pollinations AI (Flux) + Playwright | Generates background art and composites typography overlay at 1280x720. |
| **Video Assembly** | FFmpeg | Applies subtle Ken Burns motion, burns captions, loops ambient music, and exports H.264/AAC MP4. |
| **Publishing & State** | YouTube Data API v3 + SQLite + GitHub Actions | Headless OAuth uploads, persistent `state.db` git commits, and automated cron schedules. |

---

## 3. Database Schema (`data/state.db`)

### `topics` Table
Tracks every ingested story, editorial evaluation, and production status:
- `id` (INTEGER PRIMARY KEY)
- `url_hash` (TEXT UNIQUE) - SHA-256 canonical URL hash preventing duplicates
- `title` (TEXT) - Original article headline
- `source` (TEXT) - Monitored feed source name
- `summary` (TEXT) - Clean extracted text content
- `published_at` (TIMESTAMP) - Publication time
- `impact_score` (INTEGER 1–10) - Industry significance and audience relevance
- `depth_score` (INTEGER 1–10) - Availability of benchmarks and architectural depth
- `route_decision` (TEXT) - `SKIP`, `SHORT_ONLY`, or `SHORT_AND_DEEP_DIVE`
- `short_status` (TEXT) - `PENDING`, `RENDERED`, `UPLOADED`, `FAILED`
- `deep_dive_used` (BOOLEAN) - `0` if not yet compiled into a 3-day video, `1` once used
- `reasoning` (TEXT) - Editorial explanation note
- `created_at` (TIMESTAMP)

### `uploads` Table
Logs all publications for quota safety and audit trails:
- `id` (INTEGER PRIMARY KEY)
- `video_type` (TEXT) - `SHORT` or `DEEP_DIVE`
- `youtube_video_id` (TEXT) - ID returned by YouTube API
- `title` (TEXT) - Published title
- `topic_ids` (TEXT) - JSON array of included `topics.id`
- `uploaded_at` (TIMESTAMP)

---

## 4. Setup & Installation

### 1. Clone & Install Dependencies
```bash
git clone <your-repo-url>
cd youtube-autonomous-agent
python -m pip install -r requirements.txt
python -m playwright install --with-deps chromium
```

### 2. Configure Environment Variables
Create a `.env` file based on `.env.example`:
```env
GEMINI_API_KEY="your_ai_studio_key"
TAVILY_API_KEY="your_tavily_free_key"
POLLINATIONS_API_KEY="your_pollinations_key"
YOUTUBE_TOKEN_JSON='{"token": "...", "refresh_token": "...", "token_uri": "https://oauth2.googleapis.com/token", "client_id": "...", "client_secret": "...", "scopes": ["https://www.googleapis.com/auth/youtube.upload"]}'
```

---

## 5. CLI Usage

### Daily Shorts Mode
Fetches news, scores unscored topics, builds 9:16 Shorts blueprints for top 1–2 pending topics, renders video, and uploads to YouTube:
```bash
python main.py --mode daily_shorts
```

### 3-Day Deep-Dive Mode
Queries all unused topics from the last 72 hours, compiles full chapters and a "Quick Updates" recap section, renders 16:9 video with thumbnail, and uploads:
```bash
python main.py --mode deep_dive
```

### Dry-Run Mode
Runs ingestion, scoring, and blueprint generation, saving structured JSON blueprints locally in `output/blueprints/` without rendering or uploading:
```bash
python main.py --mode daily_shorts --dry-run
python main.py --mode deep_dive --dry-run
```

---

## 6. Running Tests

Execute the automated test suite covering database operations, editorial rules, blueprint contracts, and YouTube publisher mocks:
```bash
pytest tests/ -v
```

---

## 7. Cloud Automation (GitHub Actions)

The pipeline runs automatically via `.github/workflows/agent_pipeline.yml`:
- **Every 8 Hours (`0 */8 * * *`)**: Executes `python main.py --mode daily_shorts`
- **Every 3 Days (`0 14 */3 * *`)**: Executes `python main.py --mode deep_dive`
- **Manual Trigger**: Supports `workflow_dispatch` with parameters for mode and dry-run flag.
- **State Persistence**: Commits and pushes updated `data/state.db` back to the repository at the end of each run.
