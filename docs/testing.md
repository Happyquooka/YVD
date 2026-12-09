# Testing

Tests are offline and deterministic by default. The real FFmpeg binary is used
for media tests; everything else is mocked or heuristic.

## Commands

```bash
python -m compileall -q app scripts tests
python scripts/validate_environment.py
python -m pytest tests/unit tests/integration -q
python -m pytest tests/e2e -q
python -m pytest -q                  # everything
```

## Test tiers

### Unit (`tests/unit`)
- schema validation and primitive allowlist
- URL and path rejection
- config resolution, presets, redaction
- routing for both/long-form/shorts, QA, repair
- 15-stage graph construction
- subtitle chunking, timing, SRT round-trip and overlap rejection
- retry classification, transient retry, no-retry on validation
- slugify, hashing, path safety, text sanitization
- heuristic LLM contracts for script and fact check
- provider factories, mock TTS WAV output
- GitHub API dispatch inputs and auth headers (MockTransport)
- artifact checksums, ZIP layout, safe cleanup
- GitHub summary rendering

### Integration (`tests/integration`)
- thumbnail generation in landscape and portrait
- Manim scene rendering through Manim and FFmpeg conformance
- QA detects missing/tiny files and wrong resolution
- workflow YAML parses and has the exact inputs, permissions, concurrency,
  timeout, and environment-variable safety
- job prepare, exclusive lock, stale lock handling, purge

### End-to-end (`tests/e2e`)
Four full pipeline runs at test resolution:

1. `both` — long-form + dedicated portrait Shorts, documented output layout,
   package tree, checksums, execution report, ZIP layout
2. `shorts` — long-form node skipped, QA passes
3. `long_form` — Shorts node skipped
4. Failure isolation — the Shorts renderer is forced to fail; the successful
   long-form video is preserved, the run is `partial`, and the ZIP still exists

Each run uses the heuristic writer, mock TTS, no search, no assets, and no
subtitle burn-in.

## Environment controls

`tests/conftest.py` sets:

```
APP_ENV=test
LLM_PROVIDER=heuristic
SEARCH_PROVIDER=none
TTS_PROVIDER=mock
ENABLE_ASSETS=false
ENABLE_MANIM=false
BURN_SUBTITLES=false
```

The `settings` fixture redirects output and workspace to `tmp_path`, so tests do
not pollute the repository.

## Markers

Defined in `pyproject.toml`:

- `integration` — provider or FFmpeg work
- `e2e` — full pipeline (slow)
- `manim` — requires the mandatory Manim installation

Run only fast tests:

```bash
python -m pytest -m "not e2e"
```

## Continuous integration

`.github/workflows/ci.yml` runs on push, pull request, and manual dispatch:

- Python 3.12 with pip cache
- FFmpeg installation
- `pip install -e ".[dev]"`
- compile, environment validation
- unit + integration tests
- e2e smoke tests

## Local verification record

Performed in this workspace:

| Check | Result |
|-------|--------|
| `compileall app scripts tests` | pass |
| `validate_environment.py` | all fatal checks pass |
| unit tests | 92 passed |
| integration tests | 13 passed |
| e2e tests | 4 passed (~110 s) |
| full suite | 109 passed |
| offline both-formats job | completed, QA passed, valid MP4/SRT/JPEG/ZIP |

This is local verification. GitHub-hosted execution is not claimed until the
workflow is run in your repository.

## Adding tests

- Put pure contract tests in `tests/unit`.
- Use `httpx.MockTransport` for HTTP; never hit the network.
- Use small resolutions and short durations for media tests.
- Assert on artifacts and schemas, not on log strings.
- Add a routing test whenever you add a graph edge or condition.
