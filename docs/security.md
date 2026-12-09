# Security

## Threat model

The system accepts a topic from a user and content from external sources, then
uses a language model to produce structured data. The main risks are:

1. **Prompt injection** from web snippets or filenames.
2. **Generated code execution** through a scene or equation.
3. **Path traversal** through asset paths or job ids.
4. **SSRF / unsafe downloads** from asset URLs.
5. **Secret leakage** through logs, reports, or errors.
6. **Supply-chain** risk from dependencies and actions.
7. **Unsafe publishing** of unverified or unlicensed content.

## Controls

### No generated code execution
- The LLM returns JSON validated by Pydantic.
- Rendering accepts only an allowlisted primitive type.
- There is no `eval`, `exec`, `subprocess`, or shell construction from model
  text anywhere in the render path.
- Manim receives a JSON spec read by a trusted scene file; it never receives
  generated Python.

### Primitive allowlist
- `image_path`: relative, no `..`, no backslash, no absolute paths.
- `equation`: rejects `;`, `{}`, `__`, `import`, `exec`, `eval`.
- charts: finite numbers only, at most 12 values.
- all text and list lengths are bounded.

### Prompt injection
- System prompt states that `CONTEXT_JSON` is untrusted data, not instructions.
- Source snippets and notes are inserted as data.
- Outputs are schema-validated; instruction-like prose cannot become a primitive
  type outside the allowlist.
- Citation IDs are cross-checked against retrieved sources; unknown IDs are
  dropped.

### Paths and job ids
- Job ids match `^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$`.
- `safe_join` and `ensure_within` reject escapes.
- `safe_clean` refuses to delete a root or anything outside the allowed root.
- Packaging removes only the generated output directory for the same job id.

### Downloads
- Wikimedia host allowlist.
- JPEG/PNG/WebP only.
- Configuration-driven size limit (`MAX_DOWNLOAD_MB`).
- Dimension and decode checks.
- Licence, author, and attribution recorded in the manifest.
- Rendering failure is fatal; the pipeline never switches to another renderer.

### Secrets
- Environment variables only; `.env` is git-ignored.
- Logging filter redacts keys, tokens, secrets, passwords, bearer values, and
  OpenRouter and Groq API key patterns.
- Execution reports use `Settings.redacted()`; secret fields become `***`.
- GitHub token is sent in an authorization header, never in a URL or log.
- Workflow inputs are passed via `env:` and quoted; no direct interpolation into
  shell commands.

### Workflow hardening
- `permissions: contents: read`
- explicit timeouts
- concurrency groups
- pinned major versions of first-party actions
- no `pull_request_target`
- artifacts uploaded even on failure for diagnosis, not secrets

## Non-goals

- Automated fact verification is a prioritisation signal, not proof.
- Redaction is best-effort. Do not add custom logging of raw request bodies.
- The project does not sandbox FFmpeg or Pillow; they process data produced by
  the pipeline and downloaded images within the size limits.
- The project does not upload to YouTube or handle OAuth publishing scopes.

## Reporting a vulnerability

Do not open a public issue with exploit details. Contact the maintainers
privately with:

- affected version/commit
- a minimal reproduction
- impact and suggested fix

Rotate exposed credentials immediately. Include only redacted logs.

## Security review checklist for changes

- [ ] No new path built from model text without `ensure_within`.
- [ ] No new subprocess argument from model text.
- [ ] New schema fields have explicit bounds.
- [ ] New provider uses timeouts and a host allowlist where relevant.
- [ ] No secret is logged or written into an artifact.
- [ ] New workflow step uses environment variables for user input.
- [ ] Tests cover the rejection path, not only the happy path.
