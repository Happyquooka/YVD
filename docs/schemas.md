# Schemas

All contracts live in `app/schemas.py`. They are Pydantic v2 models with bounded
fields, explicit literals, and validators. LLM-facing models use
`extra="forbid"`; tolerant drafts use `extra="ignore"` where a model may add
benign commentary fields.

## Job and identity

| Model | Purpose | Key invariants |
|-------|---------|----------------|
| `JobInput` | Run request | topic 3–200; duration in {2,3,5,8,10,12}; language pattern; safe job id; notes ≤1000 |
| `Source` | Retrieved source | HTTP(S) URL only; snippet ≤800; licence metadata |
| `Finding` | Research statement | statement 8–400; ≤6 source IDs |
| `ResearchOutput` | Research artifact | findings, sources, uncertainties, provider |
| `Claim` / `FactCheckOutput` | Verification | status `supported`/`unsupported`/`uncertain`; confidence 0–1 |
| `ScriptSection` / `ScriptOutput` | Script | 1–20 sections; bounded narration; claim IDs |
| `StoryboardScene` / `Storyboard` | Scenes | duration 4–60; bounded text; transition literal |
| `Primitive` | Trusted visual | type literal; path and equation safety; chart limits |
| `VisualScenePlan` / `VisualPlan` | Visuals | renderer `programmatic`/`manim`; 1–5 primitives |
| `AssetRecord` / `AssetManifest` | Assets | licence, author, dimensions, byte size |
| `SceneAudio` / `NarrationManifest` | Audio | positive duration; provider, voice, rate, pitch |
| `VideoArtifact` / `RenderManifest` | Video outputs | kind, dimensions, fps, duration, size, paths |
| `QAIssue` / `QACheck` / `QAResult` | QA | severity `error`/`warning`; failed formats |
| `ExecutionReport` | Run report | status, timings, errors, usage, environment, limitations |

## LLM response drafts

These are the only shapes an LLM is allowed to return:

- `ResearchSynthesis` → summary + findings + uncertainties
- `FactCheckReview` → claim statuses + notes
- `ScriptDraft` → title, hook, sections, conclusion, CTA
- `StoryboardDraft` / `SceneDraft` → scenes
- `VisualPlanDraft` / `VisualPlanItem` → primitives
- `ShortPlan` → grouping of scenes into a Short

Every draft is re-validated into an internal artifact. Invalid output is retried
with validation feedback, then fails closed.

## Primitive allowlist

```text
title | bullets | stat | equation | bar_chart | line_chart | quote | image | text
```

Safety rules enforced by `Primitive`:

- `image_path` must be relative, must not contain `..` or `\`, and must not start
  with `/`.
- `equation` rejects `;`, `{`, `}`, `__`, `import`, `exec`, and `eval`.
- Chart values must be finite and at most 12; labels must match if provided.
- Text and item lengths are bounded.
- Type-specific shape rules (for example, `bullets` needs items).

## URLs

`validate_http_url` accepts only `http` and `https`. `javascript:`, `file:`,
`data:`, and other schemes are rejected before a source can be stored.

## Serialization

- Artifacts are persisted with `model_dump(mode="json")`.
- They are re-validated on load with `model_validate`.
- `StudioState` stores dictionaries, never live models, so checkpoint backends
  can serialize it.
- Datetimes are ISO-8601 strings with a UTC offset.

## Versioning

Schemas are intentionally strict. If you change a field:

1. Update the model and its validators.
2. Update the prompt that feeds the corresponding draft schema.
3. Update tests and this document.
4. Consider whether existing workspace artifacts need migration.
