"""Asset Discovery Agent: optional, licensed, cached visual assets."""

from __future__ import annotations

import logging
from typing import Any

from app.agents.base import BaseAgent
from app.config import Settings
from app.providers.assets.base import BaseAssetProvider
from app.providers.llm.base import BaseLLM
from app.schemas import AssetManifest, Storyboard, VisualPlan
from app.utils.validation import sanitize_text

logger = logging.getLogger(__name__)


class AssetDiscoveryAgent(BaseAgent):
    name = "asset_discovery"

    def __init__(
        self, settings: Settings, llm: BaseLLM, provider: BaseAssetProvider
    ) -> None:
        super().__init__(settings, llm)
        self.provider = provider

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        if not state.get("storyboard") or not state.get("visual_plan"):
            from app.utils.retry import ValidationError

            raise ValidationError("Storyboard/visual plan missing", stage="asset_discovery")
        storyboard = Storyboard.model_validate(state["storyboard"])
        visual_plan = VisualPlan.model_validate(state["visual_plan"])
        warnings: list[str] = []
        queries: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        plan_by_id = {plan.scene_id: plan for plan in visual_plan.scenes}
        for scene in storyboard.scenes:
            plan = plan_by_id.get(scene.scene_id)
            candidates = []
            if plan and plan.asset_query:
                candidates.append(plan.asset_query)
            candidates.extend(scene.asset_queries)
            if scene.visual_type_hint not in {"illustration", "footage"} and not plan:
                continue
            for query in candidates[:1]:
                cleaned = sanitize_text(query, max_length=160)
                key = (scene.scene_id, cleaned)
                if cleaned and key not in seen:
                    seen.add(key)
                    queries.append({"scene_id": scene.scene_id, "query": cleaned})
        queries = queries[:8]
        destination = self._workspace(state) / "assets"
        if not queries:
            manifest = AssetManifest(
                job_id=state["job_id"], provider=self.provider.name, assets=[]
            )
            warnings.append("No asset queries requested; Manim will render the scene from its validated primitives.")
        else:
            try:
                manifest = await self.provider.discover(
                    job_id=state["job_id"], queries=queries, destination=destination
                )
            except Exception as exc:  # never fail the video for an optional asset
                logger.warning("Asset provider failed: %s", exc)
                warnings.append(
                    f"Asset provider '{self.provider.name}' failed ({type(exc).__name__}); "
                    "Manim will render the scene from its validated primitives."
                )
                manifest = AssetManifest(
                    job_id=state["job_id"],
                    provider=self.provider.name,
                    assets=[],
                    missing_queries=[query["query"] for query in queries],
                )
            else:
                if manifest.missing_queries:
                    warnings.append(
                        f"No suitable licensed asset found for {len(manifest.missing_queries)} "
                        "query/queries; Manim will render those scenes from their validated primitives."
                    )
        if manifest.assets:
            licenses = {asset.license for asset in manifest.assets}
            warnings.append(
                f"Downloaded {len(manifest.assets)} licensed asset(s) ({', '.join(sorted(licenses))}). "
                "Attribution is included in video metadata."
            )
        self.save_artifact(state, "production", "asset_manifest.json", manifest.model_dump(mode="json"))
        logger.info(
            "Asset discovery complete: %s assets from %s",
            len(manifest.assets),
            manifest.provider,
        )
        return {
            "asset_manifest": manifest.model_dump(mode="json"),
            "warnings": warnings,
        }
