# Architecture

## Goals

1. Turn one topic into a reviewed, narrated video package with no paid API.
2. Keep every stage observable, bounded, and independently recoverable.
3. Never execute model-generated code.
4. Degrade gracefully: missing key, missing search, or a failed
   format must not destroy successful work.

## Component map

```
CLI / GitHub Actions
        │
        ▼
  JobManager ── workspace/<job_id>/   output/<job_id>/   output/<job_id>.zip
        │
        ▼
  LangGraph StateGraph (15 stages, MemorySaver or SqliteSaver)
        │
        ├── Agents (10) ──► providers (llm / search / tts / assets)
        ├── Render layer ──► Manim (required), FFmpeg post-processing
        └── Services ──► artifacts, jobs, GitHub API
```

### Layers

| Layer | Responsibility | Must not |
|-------|----------------|----------|
| `app/graph` | stage ordering, routing, retries, timing | contain media code |
| `app/agents` | one business capability per agent | execute generated code |
| `app/providers` | external capabilities behind interfaces | leak provider types into agents |
| `app/render` | Manim scene rendering, encoding, captions | call an LLM or switch renderers |
| `app/services` | filesystem lifecycle, checksums, API | know about prompts |
| `app/utils` | cross-cutting helpers | import agents |

## Data flow

1. `JobInput` is validated and normalized (`app/schemas.py`).
2. Providers are constructed once per job from `Settings`.
3. `PipelineNodes` owns the agents and exposes one coroutine per stage.
4. `build_workflow` wires the stages into a `StateGraph`.
5. Every node returns a **partial dict** merged into `StudioState`.
6. Artifacts are persisted as JSON in `workspace/<job_id>/` for debuggability.
7. `PackagingAgent` copies final media into a human-friendly output tree and
   writes a manifest, checksums, and ZIP.
8. `finalize_job` writes `execution_report.json` and refreshes the ZIP.

## State

`StudioState` is a `TypedDict` of JSON-compatible values. Models are always
stored as `model_dump(mode="json")` and re-validated when read. This keeps
checkpoints serializable across memory, SQLite, or future backends.

List fields (`errors`, `warnings`, `usage`, `timings`) use an `operator.add`
reducer so parallel or retried nodes append rather than overwrite.

## Failure isolation

- Each stage is wrapped by `PipelineNodes.stage`, which records timing and
  classified errors and retries transient failures with jittered backoff.
- Rendering is split into `render_long_form` and `render_shorts`.
- A format failure is recorded in `RenderManifest.failed_formats` and does not
  raise out of the node, so the other format can still complete.
- QA reports `failed_formats`; repair re-renders only those formats.
- Fatal stages route directly to `finalize_job`, which still tries to package
  whatever exists and marks the run `failed` or `partial` honestly.

## Determinism and cost

- The heuristic LLM is deterministic and makes no network calls.
- Search is optional; absence produces a conceptual, clearly labelled script.
- Edge TTS is free but network-bound. `TTS_PROVIDER=mock` makes runs fully
  offline.
- Manim is the only scene renderer; FFmpeg is used only for muxing, concatenation, and encoding.
- The offline path never falls back to a paid provider.

## Extensibility

To add a capability:

1. Define a schema in `app/schemas.py` (strict, bounded).
2. Add a provider interface implementation.
3. Add an agent that calls it through a validated schema.
4. Wire the agent into `PipelineNodes` and the workflow if it is a new stage.
5. Add unit tests for contracts and an integration test for the provider.

The graph, agents, and render layer do not know which concrete provider is in
use, which keeps testing and replacement straightforward.
