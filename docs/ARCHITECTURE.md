# Architecture & System Design

The Production-Grade Agentic AI YouTube Video Studio is built around a deterministic, state-driven LangGraph architecture. Rather than relying on simple prompt chaining or unstructured LLM scripts, the studio enforces strict Pydantic schemas, isolated stage execution, automated fallback protection, and programmatic multi-format rendering.

## Key Architectural Principles
1. **Typed State Machine**: All pipeline data flows through a centralized `StudioState` Pydantic model with explicit node transitions.
2. **Modular Provider Abstraction**: LLM, search, TTS, and asset discovery providers are isolated behind clean interfaces, allowing seamless swapping without core code modifications.
3. **Safe Rendering**: Prevents arbitrary LLM code execution by mapping verified structured specs to trusted rendering templates and allowlisted primitives.
4. **Resilient QA & Retry**: Automated FFprobe/FFmpeg verification intercepts corrupted outputs and triggers stage-specific retries.
