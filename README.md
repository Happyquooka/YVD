# YVD — Agentic Manim Explainer Studio

Generate original narrated concept-first explainer videos using Manim Community Edition. The visual engine animates vector fields, neural networks, graphs, matrices, timelines, equations, comparisons, and conceptual diagrams.

The creative direction is inspired by the educational principle behind 3Blue1Brown: make abstract ideas visible and intuitive. Scripts, scenes, and compositions are original; this project does not copy their videos, narration, assets, or specific scene designs.

Pipeline: live research → editorial fact review → visual script → storyboard → Edge TTS narration → Manim animation → FFmpeg audio mux → ffprobe QA → production package.

There are no fabricated citations, silent audio fallbacks, fake MP4 files, generic static-background videos, or success statuses after failed renders.

GitHub setup: create Environment Prod and add GEMINI_API_KEY as an environment secret. Open Actions, choose Generate Manim Explainer Video, and click Run workflow. This runs directly on ubuntu-latest; Docker is not used by the workflow, avoiding bind-mount permission failures.

Local Ubuntu: install ffmpeg, build-essential, pkg-config, libcairo2-dev, libpango1.0-dev, libgdk-pixbuf-2.0-0, libffi-dev, fonts-dejavu-core, and fontconfig. Create a Python 3.11 virtual environment, run pip install -e ., export GEMINI_API_KEY, then run:
    python -m app.main --topic "How does backpropagation work?" --duration 3 --format both --quality ultra

Output output/<job-id>/ includes long_form.mp4 and/or shorts.mp4, script.json, storyboard.json, research.json, qa_report.json, render_manifest.json, description.txt, tags.txt, and manifest.json.

Ultra is 1920x1080 or 1080x1920 at 30 fps with high-quality H.264 encoding, not 4K. Manim is CPU-intensive; start with a 2–3 minute topic. Gemini free-tier access depends on Google's current policy. Edge TTS requires network access. Research snippets are leads, not proof; review sources, facts, pronunciation, pacing, and final video before upload.

YouTube upload is not enabled: it requires a separately configured OAuth consent flow and YouTube Data API client. This workflow produces downloadable artifacts only.
