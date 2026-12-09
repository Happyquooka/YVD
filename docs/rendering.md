# Rendering

Rendering consumes **validated data only**. There is no path from model output
to executable code.

## Scene specification

`SceneRenderRequest` (`app/render/templates/spec.py`) contains:

- scene id, narration text, duration
- a list of allowlisted `Primitive` objects
- visual type, renderer (`programmatic` or `manim`), motion
- aspect, width, height, fps
- output path, optional trusted asset path
- theme, x264 preset/CRF, transition flag, title override, bookend flag

`build_scene_requests` joins storyboard, visual plan, narration, and assets.
Assets are accepted only if they resolve inside the job workspace.

## Allowed primitives

| Primitive | Required fields | Notes |
|-----------|-----------------|-------|
| `title` | `text` | Large heading |
| `text` | `text` | Body copy |
| `bullets` | `items` | Up to 6 |
| `stat` | `text` or `equation` | Emphasis number |
| `equation` | `equation` | No `;`, `{}`, `__`, `import`, `exec`, `eval` |
| `bar_chart` | `values`, optional `labels` | Up to 12 finite values |
| `line_chart` | `values`, optional `labels` | Up to 12 finite values |
| `quote` | `text` | Styled quote |
| `image` | `image_path` | Relative, traversal-free, workspace-bound |

Any other type fails schema validation. This is a security boundary, not a
styling preference.

## Programmatic renderer

`app/render/frames.py` draws frames with Pillow and pipes raw RGB frames into
FFmpeg (`libx264`, `yuv420p`, `+faststart`). It supports:

- animated backgrounds, grid, vignette
- staggered title and bullet reveals
- stat and equation emphasis
- animated bar and line charts
- images with rounded masks and motion (zoom/pan)
- theme-driven fonts and colours
- portrait and landscape layouts

This renderer is the reliable default and the fallback for every scene.

## Manim renderer (optional)

`app/render/manim/renderer.py` writes a JSON scene spec and invokes
`generic_scene.py` with `manim`. It:

- validates availability (`manim` binary + import)
- passes the spec through the environment, never through generated code
- enforces a timeout (`MANIM_TIMEOUT_SECONDS`)
- conforms the result to the exact requested size/fps/duration with FFmpeg
- returns `None` on any failure so the caller falls back to programmatic

Manim is never required. `ENABLE_MANIM=false` forces programmatic rendering.

## Composition

`app/render/ffmpeg/composer.py` provides:

- `mux_scene`: attach narration audio to a scene clip
- `mux_bookend`: title/outro clips
- `concat_clips`: concatenate with consistent codecs
- `finalize_video`: final encode, optional burned subtitles, optional music mix,
  faststart

`app/render/ffmpeg/probe.py` wraps `ffprobe`/`ffmpeg` for:

- stream, codec, size, fps, duration inspection
- audio duration and volume measurement
- black-frame detection
- frame extraction for thumbnails

## Long-form

- Landscape dimensions from the preset or overrides.
- Title bookend, narrated scenes, optional outro.
- Subtitles generated from scene timings.
- Thumbnail from a representative frame or the theme gradient.
- `metadata.json` includes title, description, tags, chapters, sources, licence
  notes, language, and creation time.

## Shorts

Shorts are **dedicated portrait compositions**, not crops:

- portrait dimensions from the preset
- scene grouping chosen for compact vertical storytelling
- portrait typography, margins, and safe areas
- independent narration timing, captions, thumbnail, and metadata
- their own QA and repair path

This is why a landscape-only job and a Shorts-only job can succeed or fail
independently.

## Subtitles

`app/render/subtitles/generator.py`:

- chunks text by characters and words
- distributes captions across scene duration by text weight
- writes standard SRT
- parses and validates ordering, non-overlap, positive ranges, and text
- burned in with FFmpeg when `BURN_SUBTITLES=true`, otherwise shipped as `.srt`

## Thumbnails

`app/render/thumbnails/generator.py` uses Pillow:

- background frame if available, otherwise a theme gradient
- blur, directional overlay, and lower-third band for legibility
- fitted title and subtitle text with stroke
- accent bar and brand footer
- JPEG output at the artifact's dimensions

## Quality gates

Rendering is followed by `quality_check`, which verifies presence, streams,
exact resolution/fps, duration, black frames, audio level, SRT validity,
thumbnail decodability, and metadata. Failed formats are re-rendered only.
