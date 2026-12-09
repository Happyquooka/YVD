"""Visual Planning Agent: map every scene to allowlisted primitives."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.base import BaseAgent
from app.render.templates.theme import Theme
from app.schemas import (
    JobInput,
    Primitive,
    Storyboard,
    VisualPlan,
    VisualPlanDraft,
    VisualPlanItem,
    VisualScenePlan,
)
from app.utils.validation import sanitize_text
from app.utils.retry import ValidationError

logger = logging.getLogger(__name__)
_NUMBER = re.compile(r"\b\d[\d,.]*\s*(?:%|percent|million|billion|trillion|k|bn|m)?\b", re.I)


def _fallback_plan(scene_id: str, on_screen: list[str], narration: str, visual_type: str) -> VisualScenePlan:
    title = on_screen[0] if on_screen else " ".join(narration.split()[:8])
    primitives = [Primitive(type="title", text=sanitize_text(title, max_length=110)[:120])]
    bullets = on_screen[1:4]
    if bullets:
        primitives.append(Primitive(type="bullets", items=[sanitize_text(item, max_length=110) for item in bullets]))
    elif narration:
        primitives.append(Primitive(type="text", text=sanitize_text(narration, max_length=240)))
    return VisualScenePlan(
        scene_id=scene_id,
        visual_type=visual_type if visual_type in {"animation","diagram","chart","illustration","footage","typography"} else "typography",
        renderer="programmatic",
        primitives=primitives[:5],
        motion="zoom_in",
        notes="Fallback plan generated because the visual planner omitted this scene.",
    )


class VisualPlannerAgent(BaseAgent):
    name = "visual_plan"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not state.get("storyboard"):
            raise ValidationError("Storyboard artifact is missing", stage="visual_plan")
        storyboard = Storyboard.model_validate(state["storyboard"])
        theme = Theme.load(self.settings.theme_path)
        warnings: list[str] = []
        context = {
            "topic": storyboard.title,
            "style": job_input.content_style,
            "theme": theme.name,
            "allowed_types": ["animation", "diagram", "chart", "illustration", "footage", "typography"],
            "scenes": [
                {
                    "scene_id": scene.scene_id,
                    "narration": scene.narration,
                    "visual_description": scene.visual_description,
                    "on_screen_text": scene.on_screen_text,
                    "visual_type_hint": scene.visual_type_hint,
                    "asset_queries": scene.asset_queries,
                }
                for scene in storyboard.scenes
            ],
        }
        result = await self.call_llm(
            kind="visual_plan",
            context=context,
            schema=VisualPlanDraft,
            stage="visual_plan",
        )
        draft = VisualPlanDraft.model_validate(result.data)
        by_id = {item.scene_id: item for item in draft.scenes}
        planned: list[VisualScenePlan] = []
        last_two_types: list[str] = []
        for scene in storyboard.scenes:
            item = by_id.get(scene.scene_id)
            if item is None:
                plan = _fallback_plan(
                    scene.scene_id, scene.on_screen_text, scene.narration, scene.visual_type_hint
                )
                warnings.append(f"Visual plan missing for {scene.scene_id}; fallback applied.")
            else:
                primitives = []
                for primitive in item.primitives:
                    if primitive.type == "image":
                        continue  # images are injected only by the asset layer
                    if primitive.image_path:
                        continue
                    primitives.append(primitive)
                if not any(primitive.type == "title" for primitive in primitives):
                    title = (
                        scene.on_screen_text[0]
                        if scene.on_screen_text
                        else " ".join(scene.narration.split()[:8])
                    )
                    primitives.insert(0, Primitive(type="title", text=sanitize_text(title, max_length=110)))
                if len(primitives) == 1 and scene.on_screen_text[1:]:
                    primitives.append(
                        Primitive(
                            type="bullets",
                            items=[sanitize_text(value, max_length=110) for value in scene.on_screen_text[1:4]],
                        )
                    )
                if not primitives:
                    plan = _fallback_plan(
                        scene.scene_id, scene.on_screen_text, scene.narration, scene.visual_type_hint
                    )
                else:
                    plan = VisualScenePlan(
                        scene_id=scene.scene_id,
                        visual_type=item.visual_type,
                        renderer=item.renderer,
                        primitives=primitives[:5],
                        motion=item.motion,
                        asset_query=sanitize_text(item.asset_query, max_length=200),
                        notes=sanitize_text(item.notes, max_length=300),
                    )
            if len(last_two_types) >= 2 and last_two_types[-1] == last_two_types[-2] == plan.visual_type:
                plan = plan.model_copy(update={"visual_type": "typography"})
            last_two_types.append(plan.visual_type)
            planned.append(plan)
        output = VisualPlan(
            job_id=state["job_id"],
            theme_name=theme.name,
            scenes=planned,
            consistency_notes=[sanitize_text(note, max_length=200) for note in draft.consistency_notes][:10],
        )
        self.save_artifact(state, "production", "visual_plan.json", output.model_dump(mode="json"))
        logger.info("Visual plan complete: %s scenes", len(planned))
        return {
            "visual_plan": output.model_dump(mode="json"),
            "usage": [self.usage_event(result, "visual_plan")],
            "warnings": warnings,
        }
