# Operations

## Running a job

### Local

```bash
python scripts/validate_environment.py
python -m app.main --topic "How tides work" --duration 5 --format both
```

Outputs:

- `output/<job_id>/` — package tree
- `output/<job_id>.zip` — ZIP
- `workspace/<job_id>/` — intermediate artifacts and logs context

Use `--job-id` for deterministic paths in automation.

### GitHub Actions

See `docs/github-actions.md`. Artifacts are uploaded as `video-<job_id>` and
retained for 7 days by default.

## Job lifecycle

1. `JobManager.prepare` validates the id, creates `workspace/<job_id>` and
   `output/<job_id>`, and checks free disk.
2. An exclusive lock `workspace/<job_id>/.job.lock` prevents duplicate workers.
3. A duplicate raises `DuplicateJobError`. A lock older than
   `PIPELINE_TIMEOUT_MINUTES` is treated as stale and removed.
4. The lock is released in a `finally` block.
5. `scripts/cleanup_jobs.py` removes old workspaces, output directories, and ZIPs.

## Cleanup and retention

```bash
python scripts/cleanup_jobs.py --dry-run
python scripts/cleanup_jobs.py --days 3
python scripts/cleanup_jobs.py --purge my-job-id
```

`ARTIFACT_RETENTION_DAYS` defaults to 7. GitHub artifacts also expire after 7
days. Disk space is checked before each job; `MIN_FREE_DISK_MB` prevents a run
from filling the volume.

## Monitoring

- **CLI**: human summary plus `--json` for automation.
- **State**: `stage_status`, `failed_stage`, classified errors, timings, and
  usage.
- **Package**: `execution_report.json` is the durable source of truth. It
  contains input, environment, timings, errors, warnings, QA, artifacts, and
  limitations.
- **GitHub**: the step summary shows the stage table, warnings, errors, package
  and ZIP paths. Artifacts are uploaded even on failure.
- **Logs**: JSON by default, with job/stage context and secret redaction.

## Failure handling

| Situation | Result | Recovery |
|-----------|--------|----------|
| Search unavailable | `degraded` research, conceptual script | retry later or configure Tavily |
| OpenRouter/Groq quota | stage retry with backoff, then heuristic only if explicitly allowed by policy | wait, lower frequency, or use heuristic intentionally |
| Edge TTS failure | narration stage failure | retry; mock only for testing |
| One render format fails | other format preserved, run `partial` | inspect QA/render manifest, re-run |
| QA finds a bad format | repair once by default | increase `MAX_QUALITY_REPAIRS` or fix config |
| Disk low | abort before writing | free space or raise the limit |
| Duplicate job | rejected with lock age | wait or purge the stale lock |

## Reproducing a job

- Keep the input JSON (`workspace/<job_id>/job_input.json`).
- Keep `settings_snapshot` in the execution report (secrets redacted).
- Use the same job id to overwrite a local package deliberately.
- Offline mode and the heuristic writer are deterministic; Edge TTS and the selected LLM provider
  are not byte-for-byte reproducible.

## Cost

The default path costs nothing:

- Wikipedia: keyless
- OpenRouter/Groq: model and provider-specific quotas apply
- Edge TTS: free
- FFmpeg/Pillow: local
- Manim: required locally and in GitHub Actions

There is no paid fallback. A paid provider can only be added deliberately by a
maintainer.

## Production checklist

Before publishing a generated package:

1. Watch the long-form video and every Short end to end.
2. Verify all factual and numerical claims against the listed sources.
3. Confirm the licence and attribution for every downloaded asset.
4. Confirm any user-supplied music is licensed for the intended platform.
5. Check the thumbnail text, safe areas, and readability on mobile.
6. Add branding, end screen, and platform-specific metadata.
7. Disclose synthetic narration and AI assistance where required.
8. Upload manually; this project intentionally does not publish.

## Capacity

A 2-minute draft job takes roughly a minute offline in test mode. Production
runs are dominated by TTS network time, Manim (if used), and FFmpeg encoding.
GitHub-hosted runners have enough disk for the default 7-day retention; increase
runner disk or reduce retention for heavy use.

## Incident response

- Stop new runs by disabling the workflow.
- Preserve `execution_report.json`, logs, and the failing input.
- Reproduce locally with the same job id and `--test-mode` first.
- If the failure is provider-specific, switch provider explicitly and record the
  decision; do not silently fall back to a paid service.
- Rotate any secret that may have appeared in logs; redaction is best-effort,
  not a guarantee against a custom log line you add later.
