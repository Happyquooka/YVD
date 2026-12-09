import pytest

from app.render.manim.renderer import ManimRenderer
from app.render.templates.spec import SceneRenderRequest
from app.render.templates.theme import Theme
from app.utils.retry import RenderError
from app.schemas import Primitive


def test_missing_manim_is_a_fatal_render_error(settings, tmp_path, monkeypatch):
    import app.render.manim.renderer as renderer_module

    monkeypatch.setattr(renderer_module, "manim_available", lambda: False)
    request = SceneRenderRequest(
        scene_id="required_manim",
        narration="Manim must render this scene.",
        duration=2.0,
        primitives=[Primitive(type="title", text="Required Manim")],
        visual_type="typography",
        renderer="manim",
        motion="static",
        aspect="landscape",
        width=320,
        height=180,
        fps=10,
        output_path=tmp_path / "required_manim.mp4",
        asset_path=None,
        index=1,
        total=1,
        theme=Theme.load(settings.theme_path),
    )

    with pytest.raises(RenderError, match="Manim is required"):
        ManimRenderer(settings).render(request)

    assert not request.output_path.exists()
