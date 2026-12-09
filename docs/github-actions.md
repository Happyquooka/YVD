# GitHub Actions

## Workflows

| File | Trigger | Purpose |
|------|---------|---------|
| `.github/workflows/generate-video.yml` | `workflow_dispatch` | Produce a video package |
| `.github/workflows/ci.yml` | push, pull request, manual | Compile, validate, test |

## Generate video inputs

| Input | Type | Required | Default |
|-------|------|----------|---------|
| `topic` | string | yes | — |
| `duration_minutes` | choice: 2, 3, 5, 8, 10, 12 | yes | 5 |
| `content_style` | choice | yes | educational |
| `output_format` | choice: long_form, shorts, both | yes | both |
| `language` | string | yes | en |
| `narration_voice` | string | yes | en-US-AriaNeural |
| `quality_preset` | choice: draft, standard, ultra | yes | standard |
| `job_id` | string | no | generated |

Validate input names with:

```bash
python scripts/validate_environment.py
python -m pytest tests/integration/test_repository.py -q
```

## Secrets and variables

Secrets (Settings → Secrets and variables → Actions → Secrets):

- `OPENROUTER_API_KEY` — preferred LLM provider
- `GROQ_API_KEY` — alternate LLM provider
- `SEARCH_API_KEY` — optional Tavily free tier

Variables:

- `OPENROUTER_MODEL`, `GROQ_MODEL`, `LLM_PROVIDER`, `SEARCH_PROVIDER`, `TTS_PROVIDER`,
  `ENABLE_ASSETS`, `ENABLE_MANIM`

Secrets are exposed as environment variables. User inputs are passed via `env:`
and quoted as `"${INPUT_TOPIC}"`, never interpolated directly into shell code.

## Security and reliability settings

- `permissions: contents: read`
- `concurrency` keyed by requested job id or run id, `cancel-in-progress: false`
- job timeout: 90 minutes
- pip caching via `actions/setup-python`
- FFmpeg installed explicitly
- artifact upload uses `if: always()`
- a final step fails the job only for fatal exit codes; `2` (partial) succeeds
  so partial artifacts are still delivered
- job summary includes status, stage table, warnings, errors, package and ZIP
  paths

## Artifact layout

The workflow resolves a deterministic `JOB_ID` at the start:

- input `job_id` if provided
- otherwise `<UTC timestamp>-<topic slug>-<run id>`

It collects:

```
artifacts/
  result-<JOB_ID>.json
  package/                 copied output/<JOB_ID>/
  <JOB_ID>.zip
  execution_report.json
  package_manifest.json
  execution_report.workspace.json
```

Uploaded artifact name: `video-<JOB_ID>`, retention 7 days.

## Trigger methods

### UI
Actions → Generate video → Run workflow.

### GitHub CLI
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

### Local script
```bash
export GITHUB_TOKEN="github_pat_..."      # actions:write
export GITHUB_REPOSITORY="owner/repo"
python scripts/trigger_workflow.py --topic "How tides work" --duration 5 --wait
```

The token must have **Actions: write** on the target repository. The script
prints the dispatch result and, with `--wait`, polls the latest run.

## Exit semantics

`app.main` returns:

- `0` completed
- `2` partial (at least one format exists; another failed)
- `1` failed
- `2` invalid input / configuration at startup

The workflow treats `0` and `2` as acceptable because both produce artifacts. A
fatal failure still uploads whatever exists before failing the job.

## Cost control

- Default search is keyless Wikipedia.
- OpenRouter is preferred when configured; Groq is selected when its key is available and OpenRouter is not.
- Edge TTS is free.
- `quality_preset=draft` reduces render time substantially.
- `output_format=shorts` and `long_form` avoid rendering the other format.
- `MAX_QUALITY_REPAIRS=0` disables repair for fast iteration.

## Running CI locally

The CI workflow mirrors the commands in `docs/testing.md`. You can run the same
steps without Docker:

```bash
python -m pip install -e ".[dev]"
python -m compileall -q app scripts
python scripts/validate_environment.py
python -m pytest tests/unit tests/integration -q
python -m pytest tests/e2e -q
```
