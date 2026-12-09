"""Routing and workflow construction tests."""

from __future__ import annotations

from app.graph import routing
from app.graph.workflow import STAGES, build_workflow
from app.providers.assets.factory import build_asset_provider
from app.providers.llm.factory import build_llm
from app.providers.search.factory import build_search_provider
from app.providers.tts.factory import build_tts_provider
from app.schemas import RenderManifest, VideoArtifact


def _artifact(kind: str = "long_form") -> dict:
    return VideoArtifact(
        kind=kind,
        path="/tmp/x.mp4",
        width=320,
        height=180,
        fps=10,
        duration_seconds=10,
        size_bytes=10000,
    ).model_dump(mode="json")


def _manifest(**overrides) -> dict:
    data = {
        "job_id": "job-1",
        "quality_preset": "draft",
        "engine": "programmatic",
        "long_form": _artifact(),
        "shorts": [],
    }
    data.update(overrides)
    return RenderManifest.model_validate(data).model_dump(mode="json")


def _state(fmt: str = "both", **overrides) -> dict:
    base = {
        "input": {
            "topic": "A valid topic",
            "duration_minutes": 2,
            "content_style": "educational",
            "output_format": fmt,
            "language": "en",
            "narration_voice": "en-US-AriaNeural",
            "quality_preset": "draft",
        },
        "repair_formats": [],
    }
    base.update(overrides)
    return base


class TestBasicRouting:
    def test_validate_continues(self):
        assert routing.route_after_validate(_state()) == "research"

    def test_any_failed_stage_goes_to_finalize(self):
        state = _state(failed_stage="research")
        assert routing.route_after_validate(state) == "finalize_job"
        assert routing.next_or_finalize("verify_facts")(state) == "finalize_job"

    def test_successful_stage_uses_named_next(self):
        assert routing.next_or_finalize("verify_facts")(_state()) == "verify_facts"


class TestFormatRouting:
    def test_narration_enters_long_form_first_for_both(self):
        assert routing.route_after_narration(_state("both")) == "render_long_form"

    def test_narration_skips_long_form_for_shorts_only(self):
        assert routing.route_after_narration(_state("shorts")) == "render_shorts"

    def test_narration_failure_finalizes(self):
        assert (
            routing.route_after_narration(_state("shorts", failed_stage="generate_narration"))
            == "finalize_job"
        )

    def test_long_form_then_shorts_for_both(self):
        state = _state("both", render_manifest=_manifest())
        assert routing.route_after_long_form(state) == "render_shorts"

    def test_long_form_only_skips_shorts(self):
        state = _state("long_form", render_manifest=_manifest())
        assert routing.route_after_long_form(state) == "quality_check"

    def test_existing_shorts_go_to_quality(self):
        state = _state(
            "both",
            render_manifest=_manifest(shorts=[_artifact("short")]),
        )
        assert routing.route_after_long_form(state) == "quality_check"

    def test_short_repair_skips_long_form(self):
        state = _state("both", repair_formats=["shorts"], render_manifest=_manifest())
        assert routing.route_after_long_form(state) == "render_shorts"

    def test_shorts_stage_reaches_quality(self):
        assert routing.route_after_shorts(_state()) == "quality_check"


class TestQualityRouting:
    def test_passed_quality_packages(self):
        state = _state(
            qa_results={"job_id": "job-1", "passed": True, "failed_formats": []}
        )
        assert routing.route_after_quality(state) == "package_outputs"

    def test_failed_quality_repairs(self):
        state = _state(
            qa_results={
                "job_id": "job-1",
                "passed": False,
                "failed_formats": ["shorts"],
            }
        )
        assert routing.route_after_quality(state) == "repair_or_retry"

    def test_repair_routes_to_requested_format(self):
        assert routing.route_after_repair(_state(repair_formats=["long_form"])) == "render_long_form"
        assert routing.route_after_repair(_state(repair_formats=["shorts"])) == "render_shorts"

    def test_empty_repair_packages(self):
        assert routing.route_after_repair(_state(repair_formats=[])) == "package_outputs"


class TestWorkflow:
    def test_all_fifteen_stages_are_nodes(self, settings):
        from app.graph.nodes import PipelineNodes

        pipeline = PipelineNodes(
            settings=settings,
            llm=build_llm(settings),
            search=build_search_provider(settings),
            tts=build_tts_provider(settings),
            assets=build_asset_provider(settings),
        )
        graph = build_workflow(settings, pipeline)
        node_names = set(graph.get_graph().nodes.keys())
        assert len(STAGES) == 15
        for stage in STAGES:
            assert stage in node_names
        assert "__start__" in node_names and "__end__" in node_names
