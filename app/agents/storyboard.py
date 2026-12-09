"""Storyboard Agent: script -> validated scene plan."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.base import BaseAgent
from app.schemas import (
    JobInput,
    ScriptOutput,
    Storyboard,
    StoryboardDraft,
    StoryboardScene,
)
from app.utils.retry import ValidationError

logger = logging.getLogger(__name__)
_MARKDOWN = re.compile(r"[*_`#>\[\]]+")


def _clean(text: str, limit: int = 4000) -> str:
    return re.sub(r"\s+", " ", _MARKDOWN.sub("", text or "")).strip()[:limit]


def _split_narration(text: str, max_words: int = 48) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", _clean(text, 8000))
    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        length = len(sentence.split())
        if current and count + length > max_words:
            chunks.append(" ".join(current))
            current, count = [], 0
        current.append(sentence)
        count += length
    if current:
        chunks.append(" ".join(current))
    return [chunk for chunk in chunks if len(chunk) > 20]


class StoryboardAgent(BaseAgent):
    name = "storyboard"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not state.get("script"):
            raise ValidationError("Script artifact is missing", stage="storyboard")
        script = ScriptOutput.model_validate(state["script"])
        warnings: list[str] = []
        context = {
            "topic": script.title,
            "style": job_input.content_style,
            "language": job_input.language,
            "target_seconds": job_input.target_seconds,
            "scene_target_seconds": self.settings.scene_target_seconds,
            "scene_min_seconds": self.settings.scene_min_seconds,
            "script": script.model_dump(mode="json"),
        }
        result = await self.call_llm(
            kind="storyboard",
            context=context,
            schema=StoryboardDraft,
            stage="storyboard",
        )
        draft = StoryboardDraft.model_validate(result.data)
        sections = {section.id: section for section in script.sections}
        known_sources = {sid for section in script.sections for sid in section.source_ids}
        scenes: list[StoryboardScene] = []
        for scene in draft.scenes:
            narration = _clean(scene.narration)
            if len(narration) < 10:
                continue
            section = sections.get(scene.section_id) or script.sections[0]
            words = len(narration.split())
            estimate = round(max(4.0, min(32.0, words / 2.4 + 0.9)), 1)
            duration = float(scene.duration_seconds)
            if duration <= 0 or abs(duration - estimate) > max(4.0, estimate * 0.5):
                duration = estimate
            duration = round(max(self.settings.scene_min_seconds, min(32.0, duration)), 1)
            on_screen = []
            for item in scene.on_screen_text:
                cleaned = _clean(item, 90)
                if cleaned and cleaned not in on_screen:
                    on_screen.append(cleaned)
            if not on_screen:
                on_screen = [_clean(section.heading, 90)]
            visual_type = scene.visual_type_hint
            transitions = scene.transition
            # Avoid transition overload: keep at most one non-fade in five scenes.
            if transitions != "cut" and len(scenes) % 5 != 4:
                transitions = "fade"
            scenes.append(
                StoryboardScene(
                    scene_id=f"scene_{len(scenes) + 1:02d}",
                    section_id=section.id,
                    narration=narration,
                    duration_seconds=duration,
                    visual_description=_clean(scene.visual_description, 600)
                    or f"A clear {visual_type} composition supporting the narration.",
                    animation_notes=_clean(scene.animation_notes, 400),
                    on_screen_text=on_screen[:4],
                    background=_clean(scene.background, 120) or "theme",
                    asset_queries=[
                        _clean(query, 120)
                        for query in scene.asset_queries
                        if _clean(query, 120)
                    ][:2]
                    if visual_type in {"illustration", "footage"}
                    else [],
                    transition=transitions,
                    source_ids=[sid for sid in scene.source_ids if sid in known_sources][:8],
                    visual_type_hint=visual_type,
                )
            )

        # Ensure every script section is represented.
        represented = {scene.section_id for scene in scenes}
        for section in script.sections:
            if section.id in represented:
                continue
            for chunk in _split_narration(section.narration):
                scenes.append(
                    StoryboardScene(
                        scene_id=f"scene_{len(scenes) + 1:02d}",
                        section_id=section.id,
                        narration=chunk,
                        duration_seconds=round(
                            max(4.0, min(32.0, len(chunk.split()) / 2.4 + 0.9)), 1
                        ),
                        visual_description=f"Animated typography explaining {section.heading}.",
                        animation_notes="Staggered reveal of key points with a subtle pan.",
                        on_screen_text=[_clean(section.heading, 90)],
                        background="theme",
                        asset_queries=[],
                        transition="fade",
                        source_ids=section.source_ids[:8],
                        visual_type_hint="typography",
                    )
                )
        if not scenes:
            raise ValidationError("Storyboard contains no scenes", stage="storyboard")

        # Merge until the scene count is renderable on a CI runner.
        while len(scenes) > 60:
            merged = False
            for index in range(len(scenes) - 1):
                if scenes[index].section_id == scenes[index + 1].section_id:
                    first, second = scenes[index], scenes[index + 1]
                    combined = StoryboardScene(
                        **{
                            **first.model_dump(),
                            "narration": f"{first.narration} {second.narration}"[:4000],
                            "duration_seconds": min(45.0, first.duration_seconds + second.duration_seconds),
                            "on_screen_text": (first.on_screen_text + second.on_screen_text)[:4],
                            "asset_queries": (first.asset_queries + second.asset_queries)[:2],
                        }
                    )
                    scenes[index : index + 2] = [combined]
                    merged = True
                    break
            if not merged:
                break
        for index, scene in enumerate(scenes, start=1):
            scene.scene_id = f"scene_{index:02d}"
        total = round(sum(scene.duration_seconds for scene in scenes), 2)
        output = Storyboard(
            job_id=state["job_id"],
            title=script.title,
            scenes=scenes,
            total_duration_seconds=total,
        )
        if total < job_input.target_seconds * 0.5:
            warnings.append(
                f"Storyboard duration ({total:.0f}s) is below half of the requested "
                f"{job_input.target_seconds}s."
            )
        self.save_artifact(state, "production", "storyboard.json", output.model_dump(mode="json"))
        logger.info("Storyboard complete: %s scenes, %.1fs", len(scenes), total)
        return {
            "storyboard": output.model_dump(mode="json"),
            "usage": [self.usage_event(result, "storyboard")],
            "warnings": warnings,
        }
