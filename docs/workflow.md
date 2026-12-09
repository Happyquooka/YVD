# Workflow

The workflow is a LangGraph `StateGraph` compiled in
`app/graph/workflow.py`. It has exactly 15 stages.

```
START
  │
initialize_job
  │
validate_input
  │
research
  │
verify_facts
  │
write_script
  │
create_storyboard
  │
plan_visuals
  │
discover_assets
  │
generate_narration
  │
  ├── output_format=shorts ──────────────► render_shorts
  │                                              │
  └── otherwise ──► render_long_form ──► (shorts still requested?)
                          │                    ├── yes ──► render_shorts
                          │                    └── no ───► quality_check
                          │                                   │
                          └───────────────────────────────────┘
                                                              │
                                                        quality_check
                                                              │
                                      passed / no failures ───┼──► package_outputs
                                                              │
                                      failed formats ─────────┴──► repair_or_retry
                                                                        │
                                              long_form repair ─────────┤
                                              shorts repair ────────────┤
                                              nothing to repair ────────┴──► package_outputs

package_outputs ──► finalize_job ──► END
```

Any stage that sets `failed_stage` routes to `finalize_job`. Finalisation still
packages whatever exists and reports `failed` or `partial` honestly.

## Stage wrapper

Every node is wrapped by `PipelineNodes.stage`:

- records `started_at`, `finished_at`, duration, status, and retry count
- retries only classified transient errors (`network`, `quota`, `timeout`,
  `provider`, `render`, `tts`, `asset`)
- uses jittered exponential backoff, capped at 20 seconds
- never retries validation, configuration, security, or cancelled failures
- appends an `ErrorRecord` and a `StageTiming`
- adds a `finalize_job` timing to the execution report

## State fields

| Field | Meaning |
|-------|---------|
| `job_id`, `input` | identity and validated job contract |
| `status` | `initialized`, `running`, `completed`, `partial`, `failed` |
| `stage_status` | per-stage `success`, `failed`, or `degraded` |
| `failed_stage` | first fatal stage, used by routing |
| `research`, `fact_check`, `script`, `storyboard`, `visual_plan` | JSON artifacts |
| `asset_manifest`, `narration`, `render_manifest`, `qa_results`, `package` | JSON artifacts |
| `errors`, `warnings`, `usage`, `timings` | append-only observability lists |
| `retry_counts`, `repair_formats` | retry and repair bookkeeping |
| `settings_snapshot` | redacted settings for reports |

## Format routing

- `both`: long-form first, then Shorts. If long-form succeeds but Shorts fails,
  long-form is preserved and the run is `partial`.
- `long_form`: Long-form only; Shorts node is skipped.
- `shorts`: Narration routes directly to Shorts; Long-form node is skipped.

`route_after_long_form` also prevents infinite loops: if Shorts already exist,
it goes to QA; if a repair was requested for Shorts, it enters Shorts; otherwise
it goes to QA.

## Repair

`repair_or_retry` reads `QAResult.failed_formats` and increments
`retry_counts["quality_repair"]`. The budget is `MAX_QUALITY_REPAIRS`
(default 1). When exhausted, it clears the repair list with a warning and
packages the best available outputs. Repair never touches a format that passed.

## Checkpointing

`CHECKPOINT_BACKEND=memory` (default) uses `MemorySaver`.
`CHECKPOINT_BACKEND=sqlite` uses `SqliteSaver` when the optional
`langgraph-checkpoint-sqlite` package is installed; otherwise it logs a warning
and falls back to memory. Jobs use `thread_id = job_id` and a recursion limit of
60, which is enough for the graph plus one repair cycle.

## CLI mapping

`python -m app.main` builds a `JobInput`, creates the workspace via
`JobManager`, builds providers and the graph, and invokes it with
`thread_config(job_id)`. Exit codes: `0` completed, `2` partial, `1` failed.
