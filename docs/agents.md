# Agents

Each agent has one responsibility, a strict output contract, bounded retries,
structured logging, and no ability to execute generated code. All agents inherit
`BaseAgent` (`app/agents/base.py`) for prompt loading, validated LLM calls,
artifact persistence, and usage accounting.

## Roster

| # | Agent | File | Consumes | Produces |
|---|-------|------|----------|----------|
| 1 | Research | `research.py` | topic, search results | `ResearchOutput`, `sources.json` |
| 2 | Fact Verification | `fact_checker.py` | findings, script claims | `FactCheckOutput` |
| 3 | Script | `script_writer.py` | topic, verified claims | `ScriptOutput` |
| 4 | Storyboard | `storyboard.py` | script, scene targets | `Storyboard` |
| 5 | Visual Planning | `visual_planner.py` | storyboard | `VisualPlan` |
| 6 | Asset Discovery | `asset_discovery.py` | scene queries | `AssetManifest` |
| 7 | Narration | `narration.py` | scene text | `NarrationManifest` |
| 8 | Rendering | `renderer.py` | plan, narration, assets | `RenderManifest` |
| 9 | Quality Assurance | `quality_assurance.py` | rendered artifacts | `QAResult` |
| 10 | Packaging | `packaging.py` | all artifacts | output tree, manifest, ZIP |

## Common behaviour

- **Prompting**: prompts are files under `config/prompts/`; the response schema
  is embedded as JSON and the context is passed as untrusted `CONTEXT_JSON`.
- **Validation**: every LLM response is parsed as JSON and validated by a
  Pydantic model. Code fences and surrounding prose are tolerated; invalid
  output is retried with validation feedback, then fails closed.
- **Retries**: LLM calls use `with_retries`; the graph wrapper adds stage-level
  retries for transient errors only.
- **Logging**: stage name, provider, model, token usage, and classified errors
  are logged. Secrets are redacted by the logging filter.
- **Persistence**: research, fact check, script, storyboard, visual plan, assets,
  narration, render manifest, QA, and package manifests are written to
  `workspace/<job_id>/`.

## Agent contracts

### Research
- Query: topic + style + key concepts.
- Sources: Wikipedia (keyless) or Tavily (free-tier key); each source records
  title, URL, snippet, provider, author, licence, retrieval time.
- LLM synthesises findings; citation IDs that do not match retrieved sources
  are dropped and counted as warnings. No invented URLs are accepted.
- If search is unavailable, research is marked unsourced and the script becomes
  conceptual.

### Fact Verification
- Extracts claims from findings and script.
- Statuses: `supported` (linked source), `unsupported` (numeric without source),
  `uncertain` (no direct support).
- Confidence is a prioritisation signal, not proof. The disclaimer is always
  included in the artifact.

### Script
- Produces title, hook, 2–20 sections, conclusion, CTA, target duration,
  word count, and verified claim IDs.
- Source IDs are restricted to known sources.

### Storyboard
- Splits narration into 4–60 second scenes with visual descriptions, on-screen
  text, transitions, asset queries, and source IDs.
- Total duration is checked against the request.

### Visual Planning
- Emits only allowlisted primitives: `title`, `bullets`, `stat`, `equation`,
  `bar_chart`, `line_chart`, `quote`, `image`, `text`.
- Sends every scene and bookend through Manim; rendering errors fail the stage.
- Rejects absolute paths, traversal, backslashes, and code-like equation tokens.

### Asset Discovery
- Wikimedia Commons only; host allowlist, MIME allowlist, size and dimension
  checks.
- Records author, licence, licence URL, and attribution.
- Manim is mandatory; no programmatic visual fallback exists.

### Narration
- Edge TTS by default, mock WAV in tests.
- Measures real duration with `ffprobe`; normalizes with FFmpeg when configured.
- Stores per-scene text hashes for reproducibility.

### Rendering
- Builds trusted scene requests from the visual plan.
- Long-form and Shorts are independent compositions; Shorts use portrait
  dimensions and their own scene grouping and timings.
- Adds bookends, muxes audio, burns or writes subtitles, composes thumbnails,
  and writes metadata.

### Quality Assurance
- Objective checks: presence, size, streams, resolution, fps, duration, black
  frames, audio level, subtitles, thumbnail, metadata.
- Returns `failed_formats` for repair routing; never re-renders itself.

### Packaging
- Copies only generated artifacts into a clean output tree.
- Writes `summary.md`, `sources.md`, `README.txt`, `package_manifest.json`,
  `checksums.sha256`, and the ZIP.
- Adds the final execution report and refreshes checksums/ZIP in `finalize_job`.
