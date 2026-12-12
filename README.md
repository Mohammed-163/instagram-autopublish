# Autonomous AI System

## Instagram hopeful-verse publishing pipeline

The optional calendar-motion renderer is selected only for slot 1 of the
two-post Baghdad plan dated 2026-12-13. Slot 2 and all other dates keep the
legacy renderer. Both pilot Reels request an actual ayah frame as their
Instagram cover (8 seconds for calendar motion; 1 second for static video).
Calendar motion uses procedural movement sounds only and ends on the
reflection, with no branded outro. On dates with two posts the calendar checks
a date only after two distinct live media IDs are recorded. Both pilot posts
have hourly reporting checkpoints through hour 24; comparison-only
supplementary readings do not enter automated learning.

Publishing copy prefers the standard free-tier Gemini 4 Hydrogen model;
if its key/model is unavailable it uses free-model fallback. Image vetting
and weekly planning use the lighter Flash-Lite tier. No paid-only models are
added; actual API access depends on the repository's configured Gemini project.

The Instagram pipeline now uses a **Sunday-to-Saturday weekly plan** with ten
planned posts. It distributes them as 2, 1, 2, 1, 2, 1, 1 posts per day;
two-post days use Baghdad local times **19:00 and 23:00**, and one-post days
use **19:00**. The daily generator reads the exact topic, verse key and time
from `Current_Plan`; it refuses to make an unplanned morning post.

Each Reel uses a newly downloaded free Pixabay stock photo, checks candidate
photos with Gemini, and renders a six-second 1080×1920 video with an ornamental
Quranic verse and a brief Iraqi-Arabic reflection. Add royalty-cleared `.mp3`
tracks to the repository's `mp3/` directory; one is chosen randomly per video.
GitHub Actions installs FFmpeg and the Amiri Quran font. On a local machine,
install FFmpeg and Amiri Quran (`fonts-hosny-amiri`) or set `QURAN_FONT_PATH`.

### Real performance learning

The daily insights workflow waits three days after publication, reads Instagram
reach, saves, shares, likes and comments, and sends those measurements through
the Phase 7→8 bridge into Supabase's `learning_observations` table. A row is
acknowledged only after the expected metrics are visible in that table; failed
learning writes can be retried without duplicating `Post_Performance` rows.
The Sunday strategy run aggregates up to 90 days of observations by media item
and sends top/bottom post, image-style and music performance summaries to Gemini
to shape ten distinct topics. This changes the next plan; it does not guarantee
Instagram reach or engagement. The initial plan is cold-start until measured
posts have been recorded.

### Before enabling GitHub Actions

Configure the repository Actions secrets used by the workflows: `GOOGLE_SHEET_ID`,
`GOOGLE_SERVICE_ACCOUNT_JSON_B64`, `GOOGLE_DRIVE_FOLDER_ID`,
`GOOGLE_OAUTH_TOKEN_JSON_B64`, `IG_ACCESS_TOKEN`, `IG_BUSINESS_ID`,
`GEMINI_API_KEY_1`, `GEMINI_API_KEY_IMAGE_CHECK`, `PIXABAY_API_KEY`,
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and a Supabase/Postgres connection
(`LEARNING_LAYER_DATABASE_URL` is automatically set equal to `DATABASE_URL` in
the workflows; do not give it a different value). Alternatively configure
`SUPABASE_URL` and `SUPABASE_SECRET_KEY`. The service account must
have access to the target spreadsheet, and the Phase 8 database migrations must
already be applied. Never commit real keys, account tokens, or private music.

Google Sheets remains the publishing queue and operational log. Supabase stores
the learning observations. Google Drive temporarily hosts generated Reels for
Instagram's media fetch; the cleanup workflow removes published video files at
00:00 Baghdad time.

**License note:** verify the license and Instagram-use rights for each MP3 and
stock photo before using it commercially. Add only tracks you are authorized
to publish.

---

A production-ready, event-driven autonomous AI system composed of 10
interdependent phases, fully integrated into one repository.

---

## Architecture

```
Phase 5/6  Strategy Planning, Decision & Execution
    │  DecisionCandidateApproved → ExecutionCompleted
    ▼
Phase 7    Observation Layer
    │  ObservationRecorded
    ▼
Phase 8    Learning Layer
    │  KnowledgeValidated
    ▼
Phase 9    Knowledge Coverage Intelligence Layer
    │  KnowledgeCoverageCalculated
    ▼
Phase 10   Intelligence Core
    │  RuleEvolved / StrategyEvolved / ConfidenceCalibrated (feedback)
    ▼
Phase 5/6  (feedback loop — closes the autonomous cycle)
```

Each phase is an independent Python package. Phases communicate exclusively
through events via the shared event bus or cross-phase bridges. No phase
imports another phase's implementation directly.

---

## Repository Layout

```
autonomous_ai/
├── shared/                    # Shared infrastructure
│   ├── event_bus.py           # Unified inter-phase event bus
│   └── fingerprint.py         # Canonical SHA-256 fingerprint
├── bridges/                   # Cross-phase event translators (no business logic)
│   ├── execution_to_observation.py
│   ├── observation_to_learning.py
│   ├── learning_to_coverage.py
│   ├── coverage_to_intelligence.py
│   └── intelligence_to_strategy.py
├── phase5_6/                  # Phase 5 (Strategy/Decision) + Phase 6 (Execution)
│   ├── core/                  # EventBus, DI container, DomainEvents, wiring
│   ├── database/              # Models, repositories, services, SQL migrations
│   └── engines/               # All Phase 5/6 engines
├── phase7_observation/        # Phase 7 — Observation Layer
│   └── observation/           # Bounded context (DDD layered architecture)
├── phase8_learning/           # Phase 8 — Learning Layer
│   ├── domain/                # Knowledge domain models and fingerprinting
│   ├── engine/                # LearningEngine
│   ├── service/               # LearningService
│   └── repository/            # KnowledgeRepository
├── phase9_coverage/           # Phase 9 — Knowledge Coverage Intelligence
│   ├── domain/                # Coverage models, gap detection, fingerprinting
│   ├── engine/                # KnowledgeCoverageEngine
│   ├── service/               # KnowledgeCoverageService
│   └── repository/            # KnowledgeCoverageRepository
├── phase10_intelligence/      # Phase 10 — Intelligence Core
│   └── phase10_intelligence_core/  # Full DI, all engines and services
├── migrations/
│   ├── sql/                   # Phase 5/6 SQL migrations (0001–0013, Supabase)
│   ├── phase7/                # Phase 7 Alembic migration chain
│   ├── phase8/                # Phase 8 Alembic migration chain
│   ├── phase9/                # Phase 9 Alembic migration chain
│   └── phase10/               # Phase 10 Alembic migration chain
├── tests/                     # Per-phase test directories
├── main.py                    # Single bootstrap entry point
├── requirements.txt
└── .env.example
```

---

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — at minimum set SUPABASE_URL, SUPABASE_SECRET_KEY,
# and each phase's DATABASE_URL
```

### 3. Run database migrations

**Phase 5/6 (SQL, applied to Supabase/Postgres):**
```bash
cd phase5_6
python -m database.migrate
```

**Phase 7 (Alembic):**
```bash
alembic -c migrations/phase7/alembic.ini upgrade head
```

**Phase 8 (Alembic):**
```bash
alembic -c migrations/phase8/alembic.ini upgrade head
```

**Phase 9 (Alembic):**
```bash
alembic -c migrations/phase9/alembic.ini upgrade head
```

**Phase 10 (Alembic):**
```bash
alembic -c migrations/phase10/alembic.ini upgrade head
```

### 4. Bootstrap the system

```bash
python main.py
```

---

## Running Tests

```bash
# All tests
pytest

# Per-phase
pytest phase5_6/tests/
pytest tests/phase8/
pytest tests/phase9/
pytest tests/phase10/
```

---

## Database Topology

Each phase uses its own `DATABASE_URL` environment variable. You can:

- **Single database** (recommended): point all `*_DATABASE_URL` variables at
  the same Postgres instance. Table names do not collide across phases.
- **Isolated databases**: give each phase its own database. Each Alembic
  migration chain is self-contained.

Phase 5/6 uses Supabase-managed Postgres (SQL migrations applied via
`database.migrate`). Phases 7–10 use SQLAlchemy + Alembic.

---

## Event Flow Details

| From | Event | To |
|------|-------|----|
| Phase 5 Wiring | `KnowledgeUpdated` | Phase 5/6 internal engines |
| Phase 6 Execution Engine | `ExecutionCompleted` | `bridges/execution_to_observation` → Phase 7 |
| Phase 7 Observation | `ObservationRecorded` | `bridges/observation_to_learning` → Phase 8 |
| Phase 8 Learning | `KnowledgeValidated` | `bridges/learning_to_coverage` → Phase 9 |
| Phase 9 Coverage | `KnowledgeCoverageCalculated` | `bridges/coverage_to_intelligence` → Phase 10 |
| Phase 10 Intelligence | `RuleEvolved` / `StrategyEvolved` | `bridges/intelligence_to_strategy` → Phase 5/6 |

Bridges are thin translators with no business logic. Each maps between
the two adjacent phases' event shapes and handles structural mismatches
(e.g. Phase 7's `ObservationRecorded` has different fields than Phase 8's
expected shape — the bridge normalises them).

---

## Dependency Rules (enforced by convention)

- **Engines** orchestrate → delegate to **Services** only
- **Services** own business rules → delegate to **Repositories** only
- **Repositories** access data → no business logic
- Higher phases never import lower phase implementation details
- Cross-phase calls go only through events / bridges

---

## Adding a New Phase

1. Create `phase_N/` with its own `__init__.py` that adds itself to `sys.path`
2. Add a bridge in `bridges/` connecting the preceding phase's output event
3. Import `phase_N` in `main.py` and call its bootstrap function
4. Add its Alembic chain under `migrations/phase_N/`

---

## Production TODOs

- [ ] Wire Phase 8 knowledge-lookup in `bridges/learning_to_coverage.py` for
      richer Phase 9 input (currently passes minimal data)
- [ ] Replace in-process bridges with async message broker (Kafka/RabbitMQ)
      when horizontal scaling is required
- [ ] Add health-check endpoint that verifies each phase's DB connectivity
- [ ] Configure external secrets manager instead of `.env` for production
- [ ] Add Prometheus metrics instrumentation to each engine

---

## Gemini Rotation Engine

### Overview

The `operational/gemini_rotation.py` module provides a health-aware,
configurable rotation engine for the Google Gemini API.  It manages multiple
API keys and models simultaneously, always selecting the (key, model) pair
with the best health score.

### Approved Model List (free tier only)

Only the following stable identifiers may be used — no aliases (`latest`,
`preview`, `experimental`), no Pro models, no image/video/audio/TTS/music
models:

| Model | Notes |
|-------|-------|
| `gemini-3.1-flash-lite` | Fastest, highest free quota |
| `gemini-3.5-flash-lite` | Fast general purpose |
| `gemini-3.5-flash`      | Standard |
| `gemini-3.6-flash`      | Extended capability |

### Model Configuration — Four Independent Variables

There are **four independent model variables**.  They are **never derived from
each other**.  Changing `ROTATION_MODELS` does **not** affect
`DEFAULT_TEXT_MODEL`, `IMAGE_VETTING_MODEL`, or `LEARNING_MODEL`.

| Variable | Default | Purpose |
|----------|---------|---------|
| `DEFAULT_TEXT_MODEL` | `gemini-3.5-flash-lite` | All general text generation tasks |
| `IMAGE_VETTING_MODEL` | `gemini-3.5-flash-lite` | Image selection / moderation only |
| `LEARNING_MODEL` | `gemini-3.5-flash` | Learning-layer / analysis tasks |
| `ROTATION_MODELS` | `gemini-3.1-flash-lite,...` | **Rotation engine tiebreaker order only** |

```bash
# .env — all four may be set independently
DEFAULT_TEXT_MODEL=gemini-3.5-flash-lite
IMAGE_VETTING_MODEL=gemini-3.5-flash-lite
LEARNING_MODEL=gemini-3.5-flash
ROTATION_MODELS=gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.6-flash
```

#### `ROTATION_MODELS` controls the rotation engine only

`ROTATION_MODELS` (legacy alias: `GEMINI_MODEL_ROTATION`) defines the
**tiebreaker order** used by the health-aware rotation engine when two
candidate pairs have exactly the same health score.

> **Key invariant**: changing `ROTATION_MODELS` **must never** change which
> model is used for text generation, image vetting, or learning tasks.
> Those three are controlled by their own independent env vars.

### Health-Aware Selection Algorithm

On each generation attempt the engine:

1. Collects all `(key_index, model)` pairs.
2. Excludes pairs whose key has an active `auth` error (disabled 24 h).
3. Excludes pairs still within their `retry_after` cooldown window.
4. Excludes pairs already exhausted for this call.
5. **Ranks** the remaining candidates by `priority_score()`.
6. **Selects** the highest-scoring pair — ties broken by `ROTATION_MODELS` order
   then key index (fully deterministic, no randomness).
7. Calls the API.  On success: returns.  On failure: updates health and
   repeats from step 1.

#### Selection order (health always dominates)

1. Healthy state (`health_state == HEALTHY`)
2. Cooldown state (pairs in cooldown are excluded entirely)
3. Authentication state (auth-failed keys excluded for 24 h)
4. Consecutive failures (fewer = higher score)
5. Success history (more = higher score)
6. Retry eligibility (not yet exhausted this call)

`ROTATION_MODELS` position is used **only as a tiebreaker** when two candidates
have exactly the same health score.  It is mathematically impossible for list
position to outweigh any runtime health signal.

Priority score formula (higher = better):

```
score = 1000
      - 50     × consecutive_failures        (health signal — large weight)
      + 5      × min(successes, 20)          (health signal — large weight)
      - 0.001  × model_position_in_rotation  (tiebreaker — tiny weight)
      - 0.0005 × key_index                  (tiebreaker — tiny weight)
```

The tiebreaker weights (`0.001` / `0.0005`) are deliberately smaller than the
smallest health delta (`5.0` per success point), so **any** runtime health
difference — even a single recorded success — overrides list position.

### Error Classification

| Error type | Effect |
|------------|--------|
| `auth` | Key disabled for 24 h; all models on that key excluded |
| `quota` | (key, model) pair cooled down with exponential back-off |
| `unavailable` | (key, model) pair cooled down with exponential back-off |
| `safety` | Propagated to caller immediately; **never retried** |
| `permanent` | Propagated to caller immediately; **never retried** |
| `unknown` | Treated as `unavailable` |

### Runtime Health State per Pair

Each `(key, model)` pair tracks:

- `health_state` — `healthy` / `cooling_down` / `quota_exceeded` / `authentication_failed`
- `consecutive_failures` — reset to 0 on success
- `last_failure_at` / `last_success_at` — ISO-8601 timestamps
- `retry_after` — ISO-8601 timestamp; pair unavailable until this time
- `error_type` — category of last failure
- `priority_score` — computed from the fields above (not stored)

State is persisted to `gemini_rotation_state.json` and survives across
GitHub Actions runs.

### All Configuration Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `GEMINI_API_KEY_1` | — | Primary rotation key |
| `GEMINI_API_KEY_2` | — | Secondary rotation key |
| `GEMINI_API_KEY_3` | — | Tertiary rotation key |
| `GEMINI_API_KEY_IMAGE_CHECK` | — | Dedicated key for image vetting (never competes with text quota) |
| `DEFAULT_TEXT_MODEL` | `gemini-3.5-flash-lite` | Model for all text generation tasks |
| `IMAGE_VETTING_MODEL` | `gemini-3.5-flash-lite` | Model for image selection / moderation |
| `LEARNING_MODEL` | `gemini-3.5-flash` | Model for learning-layer tasks |
| `ROTATION_MODELS` | `gemini-3.1-flash-lite,...` | Rotation engine tiebreaker order **only** |
| `GEMINI_MODEL_ROTATION` | *(alias for `ROTATION_MODELS`)* | Legacy alias — accepted for backwards compat |
| `GEMINI_STATE_FILE` | `./gemini_rotation_state.json` | Path to persistent rotation state |

### Performance learning and backups

The weekly strategy reads the last 90 days of 24-hour Instagram snapshots from
Supabase. A snapshot counts when its capture falls within 30 minutes after the
target time. Late historical snapshots remain available for reporting. The strategy
uses weighted engagement and compares median views by posting hour over four
weeks when there are enough samples. Gemini reserves two of its ten
topics for exploring new angles. Google Sheets carries the plan to daily video
generation, and Google Drive supplies the generated video to the publisher.

Run the insights job at least every 15 minutes. For GitHub Actions, retain the
external dispatch for `run-instagram-insights`; for the standalone scheduler,
the default is every 15 minutes.

Weekly backups use the existing Drive OAuth secret and an owner-only folder
named `instagram-autopublish-private-backups` in that account's My Drive. The
backup job checks folder permissions before uploading. Keep this folder private.

### Audience strategy preview

On the regular weekly strategy run, an independent **shadow** report proposes
concrete Iraqi situations and exact verse keys from the repository catalogue.
It never edits Current_Plan, sends a DM or reply, changes cadence, or changes the
opener trial. The regular workflow logs only a status; it does not share drafts
or insights in public Actions logs. In an authorized private terminal, run the
detailed report with
`python -m phase5_6.scripts.monthly_task --audience-preview` using the existing
database configuration. It previews the coming Sunday, needs no Sheets or
Gemini credentials, and won't write to the database. No new job or service is
required.

It uses distinct, on-time organic 24-hour snapshots from the preceding 56 days,
with at least 100 reach and both saves and shares present. Each Reel gets equal
weight via the median of (saves + shares) per 1,000 reached; the report also
shows median saves and shares separately. Three or more comparable examples, at
least two above the account median, and a theme median above that baseline are
required for a data-backed suggestion. Up to six slots use at most three ranked
themes and up to two ideas per theme; other slots deliberately explore. A missing
metric is not zero. Results describe historical association, not a causal
guarantee. Today's production planner does not consume this report. Compare it
with the existing plan before opting in to any live editorial changes.
