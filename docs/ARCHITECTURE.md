# Architecture

LangGraph orchestrates research, editorial fact review, script writing, storyboard validation, narration, Manim rendering, QA, and packaging. Nodes fail fast; missing or invalid artifacts stop the run.

Each script scene has a constrained visual type. Manim maps types to original vector compositions and keeps each composition visible for the matching narration duration. Horizontal and vertical renders are created separately.

Manim creates silent animation; FFmpeg muxes Edge TTS narration. ffprobe must detect audio and video streams and a plausible duration. No placeholder files or silent fallbacks are accepted.

GitHub Actions runs directly on ubuntu-latest to avoid Docker bind-mount ownership issues. Artifacts upload only after successful application completion.
