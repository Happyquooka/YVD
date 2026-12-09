# Providers

Providers isolate every external dependency behind a small interface. Agents
never import a vendor SDK directly. This is what makes offline testing and
provider replacement possible.

## LLM

Interface: `app/providers/llm/base.py`

- `BaseLLM.generate_json(kind, system, prompt, schema, stage, context)`
- Extracts a JSON object from plain text, code fences, or surrounding prose.
- Validates against a Pydantic schema.
- Retries with validation feedback up to `max_attempts`.
- Returns `LLMResult(data, text, provider, model, usage)`.

### OpenRouter (`openrouter`)
- Uses the OpenAI-compatible chat-completions API via `httpx`.
- Configured by `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, and `LLM_TEMPERATURE`.
- Default model: `openrouter/free` (override if unavailable).

### Groq (`groq`)
- Uses the OpenAI-compatible chat-completions API via `httpx`.
- Configured by `GROQ_API_KEY`, `GROQ_MODEL`, and `LLM_TEMPERATURE`.
- Default model: `openai/gpt-oss-120b` (override if unavailable).

Both adapters request JSON-object output, apply explicit request timeouts,
and classify rate-limit, authentication, network, and provider errors.

### Heuristic (`heuristic`)
- **Not an AI model.** A deterministic rule-based writer for tests and offline
  runs.
- Supports `research_synthesis`, `fact_check`, `script`, `storyboard`, and
  `visual_plan`.
- Produces valid schema output from `CONTEXT_JSON`.
- Labels its output in reports and never makes network calls.

### Selection
`build_llm(settings)` uses `settings.effective_llm_provider`:
`auto` → OpenRouter when its key exists, otherwise Groq when its key exists,
otherwise heuristic. Explicit `openrouter`, `groq`, or `heuristic` selection is
respected. Set `ALLOW_OFFLINE_LLM=false` to fail rather than run offline when
no provider key is configured.

## Search

Interface: `app/providers/search/base.py`

- `search(query, max_results, language) -> list[Source]`

### Wikipedia (`wikipedia`)
- Keyless MediaWiki API; no account required.
- Returns extracts with title, URL, author, CC BY-SA licence, retrieval time.
- Good for definitions and overviews; not a substitute for primary sources.

### Tavily (`tavily`)
- Optional free-tier key via `SEARCH_API_KEY`.
- Useful for current coverage.
- Missing key degrades to Wikipedia with a log warning.

### None (`none`)
- Deterministic offline mode; research is explicitly unsourced.

Errors are classified: timeouts/network are retryable; auth/config errors are
not. Research degrades gracefully rather than failing the pipeline.

## TTS

Interface: `app/providers/tts/base.py`

- `synthesize(text, output_path, voice, rate, pitch) -> duration_seconds`

### Edge TTS (`edge`)
- Free Microsoft Edge online voices.
- Voice id configurable per job (`NARRATION_VOICE` / `--voice`).
- Rate, pitch, and volume configurable.
- No SLA; a failure is classified and retried, then reported.

### Mock (`mock`)
- Writes a valid 24 kHz mono WAV with a quiet 220 Hz tone.
- Duration is estimated from word count.
- Used by tests and `--test-mode`; clearly labelled in reports and limitations.

## Assets

Interface: `app/providers/assets/base.py`

- `discover(job_id, queries, destination) -> AssetManifest`

### Wikimedia Commons (`wikimedia`)
- Host allowlist for upload/media endpoints.
- JPEG, PNG, WebP only.
- Size, MIME, and dimension checks.
- Records source URL, download URL, local path, author, licence, attribution,
  dimensions, and byte size.
- Any failure becomes a missing asset; Manim renders the scene using its
  validated primitives.

### Null (`none`)
- Used when `ENABLE_ASSETS=false` or in test mode.
- Returns missing queries without network calls.

## HTTP behaviour

Search, asset, and LLM providers use `httpx` with explicit timeouts. GitHub API
calls use bearer authentication and never log the token. All clients are closed
by `PipelineNodes.aclose()`.

## Adding a provider

1. Implement the relevant base class.
2. Classify failures using `app.utils.retry` errors.
3. Add it to the factory and the config literal.
4. Add unit tests with mocked HTTP responses; never hit the network in tests.
5. Document quotas, licensing, and degradation behaviour here.
