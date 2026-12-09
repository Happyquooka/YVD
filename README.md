# AI YouTube Studio

A production-oriented, free-tier-first **agentic video studio**. It researches a
topic, verifies claims, writes a script, storyboards it, plans visuals,
generates narration, renders a long-form video and dedicated portrait Shorts,
runs quality checks, repairs failed formats, and packages everything into a
downloadable ZIP.

It is built with **LangGraph**, **OpenRouter / Groq** (selectable LLM providers), **Edge TTS**,
**Manim** (optional) and **FFmpeg**. Everything runs from a single
`workflow_dispatch` in GitHub Actions, and no paid API is required.

```
workflow_dispatch ──► 15 LangGraph stages ──► output/<job_id>/ + output/<job_id>.zip
```

> This repository generates videos; it does **not** upload to YouTube. Review
> facts, rights, and platform policies before publishing.

---

## What you get

For every successful job:

- `long_form/video.mp4` — H.264/AAC landscape video with narration
- `long_form/subtitles.srt` — timed captions
- `long_form/thumbnail.jpg` — composed thumbnail
- `long_form/metadata.json` — title, description, tags, chapters, sources
- `shorts/short_XX/` — **dedicated portrait compositions**, not cropped landscape
- `production/` — research, sources, fact check, script, storyboard, visual plan,
  narration manifest, render manifest, QA report
- `sources.md`, `summary.md`, `README.txt`
- `package_manifest.json`, `checksums.sha256`, `execution_report.json`
- `output/<job_id>.zip` — the full package

---

## Architecture

```
app/
  main.py                 CLI entry point
  config.py               environment-driven settings, presets, validation
  state.py                checkpoint-safe LangGraph state
  schemas.py              all Pydantic contracts + primitive allowlist
  graph/
    workflow.py           15-stage StateGraph
    nodes.py              observable stage wrapper, bounded retries
    routing.py            format/quality/repair routing
    checkpointing.py      memory (default) or SQLite checkpoints
  agents/                 10 specialised agents
  providers/              llm · search · tts · assets (swappable interfaces)
  render/                 themes, scenes, FFmpeg, subtitles, thumbnails, Manim
  services/               job lifecycle, artifacts, GitHub API
  utils/                  retries, files, validation, secrets, timing
config/
  prompts/                5 JSON-schema prompts
  rendering/presets.json  draft / standard / ultra
  themes/default.json     colours, fonts, brand
scripts/                  environment check, trigger, cleanup, CI summary
tests/                    unit · integration · e2e (offline by default)
docs/                     12 focused documents
.github/workflows/        generate-video.yml + ci.yml
```

### The 15 stages

| # | Stage | Purpose |
|---|-------|---------|
| 1 | `initialize_job` | Create workspace, check disk, persist input |
| 2 | `validate_input` | Re-validate the job contract |
| 3 | `research` | Search + cited synthesis |
| 4 | `verify_facts` | Claim-level support status |
| 5 | `write_script` | Source-aware script |
| 6 | `create_storyboard` | Scene list with timings |
| 7 | `plan_visuals` | Allowlisted render primitives |
| 8 | `discover_assets` | Wikimedia Commons assets (optional) |
| 9 | `generate_narration` | Per-scene Edge TTS or mock WAV |
| 10 | `render_long_form` | Landscape composition |
| 11 | `render_shorts` | Independent portrait compositions |
| 12 | `quality_check` | Objective media and metadata QA |
| 13 | `repair_or_retry` | Bounded, format-isolated repair |
| 14 | `package_outputs` | Human-friendly tree, manifest, ZIP |
| 15 | `finalize_job` | Execution report, refresh checksums/ZIP |

Shorts-only jobs route straight from narration to `render_shorts`. Long-form-only
jobs skip the Shorts node. A failure in one format never destroys the other;
successful artifacts are still packaged with a `partial` status.

---

## Quick start (local)

Requirements: **Python ≥ 3.11**, **FFmpeg/ffprobe**. Manim is optional.

```bash
git clone <your-repo> && cd opencode
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # edit if you have an OpenRouter or Groq key
python scripts/validate_environment.py
```

### Offline smoke test (no keys, no network)

```bash
python -m app.main \
  --topic "How tides work" \
  --duration 2 \
  --format both \
  --test-mode \
  --json
```

`--test-mode` uses the deterministic offline writer, mock TTS, no search, no
asset downloads, low resolution, and 12 fps. It exercises the full pipeline and
finishes in about a minute.

### Real run with OpenRouter or Groq + Edge TTS

```bash
export OPENROUTER_API_KEY="your-openrouter-key"
# Optional alternative / fallback:
export GROQ_API_KEY="your-groq-key"
python -m app.main \
  --topic "How tides work" \
  --duration 5 \
  --format both \
  --style educational \
  --voice en-US-AriaNeural \
  --quality standard
```

With `LLM_PROVIDER=auto`, OpenRouter is selected when its key is present; otherwise Groq is selected, then the clearly labelled deterministic offline writer. Set `LLM_PROVIDER=openrouter` or `LLM_PROVIDER=groq` to select a provider explicitly. Set `ALLOW_OFFLINE_LLM=false` to prevent offline fallback when the selected provider key is missing.

---

## GitHub Actions

The workflow is `.github/workflows/generate-video.yml`. Add repository secrets:

| Secret | Required | Purpose |
|--------|----------|---------|
| `OPENROUTER_API_KEY` | recommended | OpenRouter model access |
| `GROQ_API_KEY` | optional | Groq model access; selected automatically when the OpenRouter key is absent |
| `SEARCH_API_KEY` | optional | Tavily free tier; Wikipedia needs no key |

Optional repository variables: `OPENROUTER_MODEL`, `GROQ_MODEL`, `LLM_PROVIDER`,
`SEARCH_PROVIDER`, `TTS_PROVIDER`, `ENABLE_ASSETS`, `ENABLE_MANIM`.

### Trigger from the UI

**Actions → Generate video → Run workflow** and fill in the inputs.

### Trigger with `gh`

```bash
gh workflow run generate-video.yml \
  -f topic="How tides work" \
  -f duration_minutes=5 \
  -f content_style=educational \
  -f output_format=both \
  -f language=en \
  -f narration_voice=en-US-AriaNeural \
  -f quality_preset=standard
```

### Trigger from Python

```bash
export GITHUB_TOKEN="github_pat_..."        # actions:write
export GITHUB_REPOSITORY="owner/repo"
python scripts/trigger_workflow.py \
  --topic "How tides work" --duration 5 --format both --wait
```

### Workflow inputs

| Input | Values | Default |
|-------|--------|---------|
| `topic` | 3–200 chars | required |
| `duration_minutes` | 2, 3, 5, 8, 10, 12 | 5 |
| `content_style` | educational, documentary, cinematic, technical, explainer | educational |
| `output_format` | long_form, shorts, both | both |
| `language` | e.g. `en`, `es`, `de` | en |
| `narration_voice` | Edge TTS voice id | en-US-AriaNeural |
| `quality_preset` | draft, standard, ultra | standard |
| `job_id` | optional safe id | generated |

The workflow runs with `permissions: contents: read`, a concurrency group, a
90-minute timeout, pip caching, and uploads `video-<job_id>` artifacts **even on
failure**. It writes a Markdown run summary with stage status, warnings, errors,
and package locations.

---

## CLI reference

```text
python -m app.main --topic TOPIC [--duration {2,3,5,8,10,12}]
  [--style {educational,documentary,cinematic,technical,explainer}]
  [--format {long_form,shorts,both}] [--language en] [--voice VOICE]
  [--quality {draft,standard,ultra}] [--job-id ID] [--notes TEXT]
  [--music] [--llm {auto,openrouter,groq,heuristic}] [--search {wikipedia,tavily,none}]
  [--tts {edge,mock}] [--assets|--no-assets] [--test-mode] [--json]
```

Exit codes: `0` completed, `2` partial (some format failed), `1` failed,
`2` configuration/input error.

---

## Quality assurance and repair

QA inspects every artifact for:

- file presence and plausible size
- video + audio streams
- exact expected resolution and fps
- duration windows
- black-frame ratio
- audio peak/mean level
- subtitle validity and timing overlaps
- thumbnail decodability and dimensions
- metadata presence

Failing formats are routed to `repair_or_retry`, which re-renders **only** the
failed format, bounded by `MAX_QUALITY_REPAIRS` (default 1). The successful
format is preserved. If repair is exhausted, the best available outputs are
packaged with status `partial`.

---

## Tests

All tests are offline by default.

```bash
python -m compileall -q app scripts
python scripts/validate_environment.py
python -m pytest tests/unit tests/integration -q
python -m pytest tests/e2e -q
```

Coverage includes schemas, primitive allowlist, routing, graph construction,
providers, retries, subtitles, thumbnails, scene rendering, QA failure
detection, packaging, workflow YAML, job locking, and four full pipeline runs
(both, shorts-only, long-form-only, and a Shorts-failure isolation run).

### Verified locally

- Python **3.14.2**, FFmpeg **6.1.1**, LangGraph, Pydantic 2.14.4, Pillow 13,
  edge-tts 7.4.2
- `compileall`: pass
- `validate_environment.py`: all fatal checks pass
- `pytest tests/unit`: **92 passed**
- `pytest tests/integration`: **13 passed**
- `pytest tests/e2e`: **4 passed** (~110 s total)
- Full suite: **109 passed**
- Offline job output: `completed`, QA passed, valid MP4/SRT/JPEG/ZIP

GitHub Actions execution is **not** claimed as verified until you push this
repository and run the workflow in your own account.

---

## Configuration

All configuration is environment-driven; see `.env.example`. Key variables:

| Variable | Default | Notes |
|----------|---------|-------|
| `OPENROUTER_API_KEY` | empty | Preferred provider in `auto` mode |
| `GROQ_API_KEY` | empty | Used when OpenRouter key is absent in `auto` mode |
| `LLM_PROVIDER` | `auto` | `auto`, `openrouter`, `groq`, `heuristic` |
| `SEARCH_PROVIDER` | `wikipedia` | keyless default; `tavily`, `none` |
| `TTS_PROVIDER` | `edge` | `edge` or `mock` |
| `DEFAULT_VIDEO_QUALITY` | `standard` | preset file |
| `VIDEO_WIDTH`/`VIDEO_HEIGHT` | 1920×1080 | long-form |
| `SHORTS_WIDTH`/`SHORTS_HEIGHT` | 1080×1920 | portrait |
| `BURN_SUBTITLES` | true | burn-in when supported |
| `ENABLE_MANIM` | true | falls back to programmatic |
| `ENABLE_ASSETS` | true | Wikimedia only |
| `MAX_RETRIES` | 2 | per-stage transient retries |
| `MAX_QUALITY_REPAIRS` | 1 | repair budget |
| `CHECKPOINT_BACKEND` | memory | optional `sqlite` |
| `MIN_FREE_DISK_MB` | 2048 | abort early if disk is low |

Presets live in `config/rendering/presets.json`; the theme lives in
`config/themes/default.json`.

---

## Security model

- **No model-generated code is executed.** LLM output is validated into a
  typed schema; rendering accepts only an allowlisted set of primitives.
- No absolute paths, `..`, backslashes, shell syntax, or code in equations.
- Asset downloads are restricted to an allowlist of Wikimedia hosts, with size,
  MIME, and dimension checks; licence and author are recorded.
- Secrets are never logged; redaction covers API keys, tokens, and bearer values.
- Job IDs and workspace paths are sanitized and traversal-checked.
- Workflow secrets are passed as environment variables, never interpolated into
  shell commands.
- No automatic publishing or credential-bearing uploads.

---

## Limitations

- Automated QA cannot judge factual accuracy, taste, or editorial quality.
- The heuristic writer is a deterministic **test** fallback, not an author.
- Wikipedia is useful for definitions but not a substitute for primary sources.
- Edge TTS is a free external service without an SLA.
- Manim is optional; unusual scenes fall back to the programmatic renderer.
- Music must be supplied by you and must be licensed for your use.
- YouTube upload, scheduling, thumbnails A/B tests, and analytics are out of scope.
- The pipeline is validated locally; GitHub-hosted execution must be verified in
  your repository.

## Production-readiness

**Suitable for supervised production** with a human review step before
publishing: contracts are strict, retries are bounded, formats are isolated,
artifacts are checksummed, and failures are reported precisely.

**Not yet suitable for unattended publishing**: there is no editorial review,
no rights clearance for user-supplied music, no platform upload, and automated
fact verification is a prioritisation signal rather than proof.

---

## Documentation

- [Architecture](docs/architecture.md)
- [Agents](docs/agents.md)
- [Workflow](docs/workflow.md)
- [Configuration](docs/configuration.md)
- [Providers](docs/providers.md)
- [Rendering](docs/rendering.md)
- [Schemas](docs/schemas.md)
- [Testing](docs/testing.md)
- [GitHub Actions](docs/github-actions.md)
- [Operations](docs/operations.md)
- [Security](docs/security.md)
- [Troubleshooting](docs/troubleshooting.md)

## License

MIT. See [LICENSE](LICENSE).
