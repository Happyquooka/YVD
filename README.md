# Production-Grade Agentic AI YouTube Video Studio

Welcome to the **Production-Grade Agentic AI YouTube Video Studio**, a complete, robust, testable, and fault-tolerant system designed to autonomously research, fact-check, script, storyboard, plan visuals, discover assets, narrate, render (Manim & FFmpeg), quality-assure, and package professional-grade YouTube Long-Form (16:9) and Shorts (9:16) videos.

---

## System Architecture Diagram

```
User / API Trigger (workflow_dispatch)
  │
  ▼
GitHub Actions Workflow (Ubuntu runner, FFmpeg, Python 3.11)
  │
  ▼
LangGraph Orchestration Engine (Typed State & Conditional Routing)
  ├── 1. Research Agent (DuckDuckGo / Free Web API)
  ├── 2. Fact Verification Agent (Confidence scoring & claim validation)
  ├── 3. Script Writing Agent (Structured multi-scene script)
  ├── 4. Storyboard Agent (Scene breakdown & visual specs)
  ├── 5. Visual Planning Agent (Theming & dynamic layout mapping)
  ├── 6. Asset Discovery Agent (Free commercially usable assets & fallback)
  ├── 7. Narration Agent (Edge TTS natural voice synthesis & subtitle sync)
  ├── 8. Animation & Rendering Agent (Manim + FFmpeg composition & thumbnail generator)
  ├── 9. Quality Assurance Agent (FFprobe validation & error recovery)
  └── 10. Packaging Agent (Structured output directory & metadata manifest)
  │
  ▼
GitHub Actions Artifact Upload (output/JOB_ID/)
  │
  ▼
Manual Review & Upload to YouTube Studio (studio.youtube.com)
```

---

## Complete Project Directory Structure

```
ai-youtube-studio/
  .github/
    workflows/
      generate-video.yml

  app/
    __init__.py
    main.py
    config.py
    logging_config.py
    schemas.py
    state.py

    agents/
      research.py
      fact_checker.py
      script_writer.py
      storyboard.py
      visual_planner.py
      asset_discovery.py
      narration.py
      renderer.py
      quality_assurance.py
      packaging.py

    graph/
      workflow.py
      nodes.py
      routing.py
      checkpointing.py

    providers/
      llm/
      search/
      tts/
      assets/

    render/
      manim/
      ffmpeg/
      subtitles/
      thumbnails/
      templates/

    services/
      github_actions.py
      job_manager.py
      artifact_manager.py

    utils/
      files.py
      validation.py
      retry.py
      timing.py

  config/
    themes/
    rendering/
    prompts/

  scripts/
    trigger_workflow.py
    validate_environment.py
    cleanup_jobs.py

  tests/
    unit/
    integration/
    e2e/

  docs/
    ARCHITECTURE.md
    AGENTS.md
    INSTALLATION.md
    CONFIGURATION.md
    OPERATIONS.md
    TROUBLESHOOTING.md
    SECURITY.md
    TESTING.md
    MAINTENANCE.md
    COST_MANAGEMENT.md
    VIDEO_PRODUCTION.md
    GITHUB_ACTIONS.md

  output/
  workspace/

  .env.example
  .gitignore
  pyproject.toml
  README.md
  LICENSE
```

---

## Technology Stack & Free-Tier Strategy

- **Orchestration**: LangGraph & LangChain (Typed state, explicit node transitions, conditional routing).
- **LLM**: Google Gemini API via `langchain-google-genai` (Free-tier first, configurable via environment variables).
- **Search**: DuckDuckGo search integration (Free, no paid API keys required).
- **TTS**: Edge TTS (`edge-tts`) for natural AI narration across multiple voices.
- **Rendering & Animation**: Manim (programmatic vector animations) & FFmpeg (video/audio composition, subtitle merging, and format conversion).
- **Execution Infrastructure**: GitHub Actions on Ubuntu runners (ephemeral, zero paid cloud VPS required).
- **Storage & Distribution**: GitHub Actions Artifacts (downloadable ZIP packages).

---

Shin-level operational documentation and setup instructions are provided in the repository. Push the repository to GitHub, configure `GEMINI_API_KEY` as a repository secret, and trigger video generation instantly via cURL, Python, or the GitHub Actions UI.
