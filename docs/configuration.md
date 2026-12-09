# Configuration

Configuration is environment-first. A local `.env` file is loaded when present;
GitHub Actions supplies the same names from secrets and variables. The single
source of truth is `app/config.py` (`Settings`, a `pydantic-settings` model).

Copy `.env.example` to `.env` and edit only what you need. Never commit `.env`.

## Runtime

| Variable | Default | Description |
|----------|---------|-------------|
| `APP_ENV` | `local` | `local`, `github`, `test`, `production` |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `LOG_JSON` | `true` | Structured JSON logs |
| `OUTPUT_DIR` | `output` | Final package root |
| `WORKSPACE_DIR` | `workspace` | Intermediate artifacts, locks, checkpoints |

## LLM

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENROUTER_API_KEY` | empty | OpenRouter API key |
| `OPENROUTER_MODEL` | `openrouter/free` | OpenRouter model id |
| `GROQ_API_KEY` | empty | Groq API key |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model id |
| `LLM_TEMPERATURE` | `0.4` | 0.0–2.0 |
| `LLM_PROVIDER` | `auto` | `auto`, `openrouter`, `groq`, `heuristic` |
| `ALLOW_OFFLINE_LLM` | `true` | If false, do not use the offline heuristic |
| `LLM_TIMEOUT_SECONDS` | `120` | Per-call timeout |
| `LLM_MAX_ATTEMPTS` | `3` | JSON-validation attempts |

`auto` prefers OpenRouter, then Groq, then the deterministic heuristic writer.
Set `LLM_PROVIDER` explicitly to pin a provider.

## Search

| Variable | Default | Description |
|----------|---------|-------------|
| `SEARCH_PROVIDER` | `wikipedia` | `wikipedia`, `tavily`, `none` |
| `SEARCH_API_KEY` | empty | Tavily key (optional) |
| `SEARCH_MAX_RESULTS` | `6` | 1–15 |
| `SEARCH_TIMEOUT_SECONDS` | `20` | 5–120 |

`tavily` without a key logs a warning and uses keyless Wikipedia.

## Text to speech

| Variable | Default | Description |
|----------|---------|-------------|
| `TTS_PROVIDER` | `edge` | `edge` or `mock` |
| `TTS_VOICE` | `en-US-AriaNeural` | Edge voice id |
| `TTS_RATE` | `+0%` | Edge rate |
| `TTS_PITCH` | `+0Hz` | Edge pitch |
| `TTS_VOLUME` | `+0%` | Edge volume |
| `TTS_TIMEOUT_SECONDS` | `90` | 15–300 |

`mock` produces a valid, audible test tone WAV and requires no network. It is
labelled as a test tone in reports.

## Video

| Variable | Default | Description |
|----------|---------|-------------|
| `DEFAULT_VIDEO_QUALITY` | `standard` | `draft`, `standard`, `ultra` |
| `DEFAULT_OUTPUT_FORMAT` | `both` | `long_form`, `shorts`, `both` |
| `VIDEO_FPS` | `30` | 10–60 |
| `VIDEO_WIDTH` / `VIDEO_HEIGHT` | `1920` / `1080` | Long-form |
| `SHORTS_WIDTH` / `SHORTS_HEIGHT` | `1080` / `1920` | Portrait Shorts |
| `SHORTS_TARGET_SECONDS` | `45` | 10–179 |
| `SHORTS_MAX_COUNT` | `3` | 1–10 |
| `BURN_SUBTITLES` | `true` | Burn-in when supported |
| `BACKGROUND_MUSIC_PATH` | empty | Optional licensed music |
| `MUSIC_VOLUME` | `0.12` | 0.0–1.0 |
| `ENABLE_MANIM` | `true` | Required; false fails runtime validation |
| `ENABLE_ASSETS` | `true` | Wikimedia asset discovery |
| `MAX_DOWNLOAD_MB` | `15` | Per-asset limit |
| `REQUEST_TIMEOUT_SECONDS` | `30` | HTTP timeout |

## Reliability

| Variable | Default | Description |
|----------|---------|-------------|
| `MAX_RETRIES` | `2` | Transient retries per stage |
| `MAX_QUALITY_REPAIRS` | `1` | Repair cycles |
| `ARTIFACT_RETENTION_DAYS` | `7` | Cleanup window |
| `CHECKPOINT_BACKEND` | `memory` | `memory` or `sqlite` |
| `PIPELINE_TIMEOUT_MINUTES` | `120` | Also used to expire stale locks |
| `MIN_FREE_DISK_MB` | `2048` | Abort early when low |
| `SCENE_MIN_SECONDS` | `4.0` | Minimum scene duration |
| `SCENE_TARGET_SECONDS` | `18.0` | Target scene duration |

## Paths and tools

| Variable | Default |
|----------|---------|
| `THEME_PATH` | `config/themes/default.json` |
| `RENDERING_PRESETS_PATH` | `config/rendering/presets.json` |
| `PROMPTS_DIR` | `config/prompts` |
| `MANIM_TIMEOUT_SECONDS` | `600` |
| `PYTHON_EXECUTABLE` | `python3` |

## GitHub trigger utility

| Variable | Default | Description |
|----------|---------|-------------|
| `GITHUB_TOKEN` | empty | Fine-grained token with `actions:write` |
| `GITHUB_REPOSITORY` | `owner/repo` | Target repository |
| `GITHUB_API_URL` | `https://api.github.com` | API base |
| `GITHUB_WORKFLOW_FILE` | `generate-video.yml` | Workflow file |
| `GITHUB_REF` | `main` | Branch/tag to run |

## Quality presets

`config/rendering/presets.json` controls resolution, fps, x264 preset/CRF,
audio bitrate, Manim quality, normalisation, and subtitle burn-in.

| Preset | Long | Shorts | FPS | CRF | Use |
|--------|------|--------|-----|-----|-----|
| `draft` | 1280×720 | 720×1280 | 24 | 28 | fast iteration |
| `standard` | 1920×1080 | 1080×1920 | 30 | 20 | normal |
| `ultra` | 1920×1080 | 1080×1920 | 30 | 16 | final |

`--test-mode` overrides resolution and fps to tiny values and disables subtitle
burn-in and repairs, keeping CI fast.

## Themes

`config/themes/default.json` defines colours, font filenames, ratios, corner
radius, transitions, brand, grid opacity, and vignette opacity. Fonts are
resolved from common Linux/macOS font directories with a Pillow fallback.

## Validation

`Settings.validate_runtime()` checks FFmpeg/ffprobe, creates output/workspace
directories, checks free disk, verifies theme and prompt paths, and returns
non-fatal warnings (for example, missing OpenRouter/Groq keys). `scripts/validate_environment.py`
adds import, binary, file, and graph-build checks.
