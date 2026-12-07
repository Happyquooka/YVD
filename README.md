# YVD — Agentic Manim Explainer Studio

Generate original narrated concept-first explainer videos using Manim Community Edition. The visual engine animates vector fields, neural networks, graphs, matrices, timelines, equations, comparisons, and conceptual diagrams.

The creative direction is inspired by the educational principle behind 3Blue1Brown: make abstract ideas visible and intuitive. Scripts, scenes, and compositions are original; this project does not copy their videos, narration, assets, or specific scene designs.

## Pipeline

Live research → editorial fact review → visual script → storyboard → Edge TTS narration → Manim animation → FFmpeg audio mux → ffprobe QA → production package.

## LLM provider configuration

Groq is the required primary provider. Gemini is an optional fallback used only when its key is configured.

1. In GitHub, open **Settings → Environments → Prod**.
2. Add **GROQ_API_KEY** as an environment secret. This is required.
3. Optionally add **GEMINI_API_KEY** as an environment secret to enable fallback.
4. Do not add a retired Gemini model override. The workflow uses Groq model `openai/gpt-oss-120b` by default and optional Gemini `gemini-3.5-flash-lite`.
5. To override models, set `GROQ_MODEL` or `GEMINI_MODEL` in the workflow environment.

The Groq model ID is selected from Groq's production model catalogue. Provider model availability and account limits can change; check the live catalogue if the provider returns a model-not-found error.

## Run with GitHub Actions

Open **Actions → Generate Manim Explainer Video → Run workflow**. The job runs directly on `ubuntu-latest`; Docker is not used by the workflow, avoiding bind-mount permission failures.

## Local Ubuntu

Install ffmpeg, build-essential, pkg-config, libcairo2-dev, libpango1.0-dev, libgdk-pixbuf-2.0-0, libffi-dev, fonts-dejavu-core, and fontconfig. Create a Python 3.11 virtual environment, then:

    pip install -e .
    export GROQ_API_KEY="your-key"
    # Optional fallback:
    export GEMINI_API_KEY="your-gemini-key"
    python -m app.main --topic "How does backpropagation work?" --duration 3 --format both --quality ultra

## Output

The `output/<job-id>/` package includes long-form and/or Shorts MP4s, script, storyboard, research, QA report, render manifest, description, tags, and manifest.

Ultra is 1920x1080 or 1080x1920 at 30 fps with high-quality H.264 encoding, not 4K. Manim is CPU-intensive; start with a 2–3 minute topic. Edge TTS requires network access. Research snippets are leads, not proof; review sources, facts, pronunciation, pacing, and the final video before upload.

YouTube upload is not enabled: it requires a separately configured OAuth consent flow and YouTube Data API client. This workflow produces downloadable artifacts only.
