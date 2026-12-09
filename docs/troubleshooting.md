# Troubleshooting

Start with:

```bash
python scripts/validate_environment.py
python -m pytest tests/unit tests/integration -q
```

## Configuration and startup

### `FFmpeg/ffprobe is not installed`
Install FFmpeg:

```bash
sudo apt-get update && sudo apt-get install -y ffmpeg
```

Confirm with `ffmpeg -version` and `ffprobe -version`.

### `Theme file not found` / `Prompts directory not found`
Run from the project root (`opencode/`) or set absolute paths:

```bash
export THEME_PATH="$PWD/config/themes/default.json"
export PROMPTS_DIR="$PWD/config/prompts"
export RENDERING_PRESETS_PATH="$PWD/config/rendering/presets.json"
```

### `Only N MB free ... MIN_FREE_DISK_MB`
Free disk space or lower `MIN_FREE_DISK_MB` (minimum 256). Clean old jobs:

```bash
python scripts/cleanup_jobs.py --dry-run
python scripts/cleanup_jobs.py --days 3
```

### `Job ... is already running or was not cleaned up`
A stale lock exists. Wait for `PIPELINE_TIMEOUT_MINUTES`, or remove it
deliberately:

```bash
python scripts/cleanup_jobs.py --purge <job_id>
```

### `OPENROUTER_API_KEY or GROQ_API_KEY is required...`
You set `LLM_PROVIDER=openrouter` or `LLM_PROVIDER=groq` with `ALLOW_OFFLINE_LLM=false`. Either add a key or
use `LLM_PROVIDER=auto`/`heuristic`.

## LLM

### `LLM output for 'script' failed schema validation`
The model returned malformed or out-of-contract JSON. The client retries with
feedback. If it persists:

- use `a JSON-capable OpenRouter or Groq model` or another JSON-capable model
- lower temperature
- inspect the workspace artifact for the exact validation error
- fall back to `LLM_PROVIDER=heuristic` for a smoke run

### OpenRouter or Groq quota / 429
The stage retries with backoff, then fails or degrades according to policy.
Wait for the free-tier reset or reduce run frequency. There is no paid fallback.

## Search and research

### `No live sources were retrieved`
Expected when `SEARCH_PROVIDER=none` or the network is unavailable. The script is
conceptual and clearly labelled. Configure Wikipedia (default) or Tavily.

### Tavily warning without a key
`SEARCH_PROVIDER=tavily` without `SEARCH_API_KEY` falls back to Wikipedia. Set
the key or use `wikipedia` explicitly.

## TTS and narration

### Edge TTS fails or times out
- Check network access.
- Increase `TTS_TIMEOUT_SECONDS`.
- Verify the voice id (for example `en-US-AriaNeural`).
- Use `TTS_PROVIDER=mock` only to validate the pipeline, not to publish.

### `Narration is a synthetic test tone`
You are in `mock` mode. This is intentional for tests. Reports label it.

## Rendering

### One format failed but the other succeeded
This is expected isolation. Check `render_manifest.json` and `qa.json`. The run
status is `partial`. Repair only re-renders the failed format.

### Manim scene fails
Manim is mandatory. If the binary or import is missing, the job stops instead of switching renderers. Install the required system libraries and Python dependency. Check:

```bash
manim --version
python -c "import manim; print(manim.__version__)"
```

### `FFmpeg frame pipe failed` / `FFmpeg failed for scene`
Usually invalid dimensions, an unsupported pixel format, or a timeout. Confirm
width/height are even and ≥ 64, and check free CPU/disk.

### Black frames or silent audio warnings
- Black frames: a scene may be mostly background; check the visual plan.
- Silent audio: verify narration duration and normalisation; mock TTS uses a
  quiet tone specifically to avoid false silence failures.

## QA and repair

### `Quality repair budget exhausted`
Default is one repair. Increase `MAX_QUALITY_REPAIRS` or fix the root cause
(resolution mismatch, missing audio, bad subtitles). The best available outputs
are still packaged as `partial`.

### QA reports `resolution` mismatch
Check the preset and any `*_OVERRIDE` values. Shorts must be portrait; long-form
must be landscape. Test mode deliberately uses tiny dimensions.

## Packaging and artifacts

### ZIP missing but videos exist
`finalize_job` could not refresh the package. Check the warning in
`execution_report.json`. The output directory usually still contains the files.

### `checksums.sha256` mismatch
A file changed after packaging. Re-run or inspect the manifest. Do not trust a
modified package.

### GitHub artifact is empty
The workflow logs package collection. Confirm the resolved `JOB_ID` in the
summary and that `output/<JOB_ID>` exists. The upload step uses `if: always()`.

## GitHub Actions

### `Workflow 'generate-video.yml' was not found`
Push the workflow to the branch in `GITHUB_REF`, or dispatch with `--ref`.

### `GitHub rejected the token`
The token needs **Actions: write** on the target repository and access to the
workflow. `GITHUB_REPOSITORY` must be `owner/repo`.

### Inputs rejected with HTTP 422
The workflow input names or choices changed. Run
`python -m pytest tests/integration/test_repository.py -q` and compare with the
workflow file.

## Tests

### E2E tests are slow
They render real media. Use `-m "not e2e"` for fast feedback. E2E uses tiny
resolutions and 2-minute requests.

### `PyYAML` parses `on` as `True`
That is YAML 1.1 behaviour. The repository test handles both `on` and `True`.

## Getting help

Collect:

- the command or workflow run URL
- `execution_report.json`
- the relevant stage logs
- `python scripts/validate_environment.py --json`

Redact secrets before sharing.
