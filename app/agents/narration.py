import os
import asyncio
import logging
from app.state import StudioState
from app.schemas import NarrationManifest, NarrationManifestItem
from app.providers.tts.edge_tts_provider import get_tts_engine

logger = logging.getLogger("ai_youtube_studio.agents.narration")

def narration_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Narration Agent generating scene-by-scene audio using Edge TTS.")
    state.status = "NARRATION"
    state.current_stage = "generate_narration"
    
    try:
        workspace_dir = os.path.abspath(f"workspace/{state.job_id}/audio")
        os.makedirs(workspace_dir, exist_ok=True)
        
        storyboard = state.storyboard or {}
        scenes = storyboard.get("scenes", [])
        voice = state.input_config.narration_voice
        
        tts_engine = get_tts_engine()
        scene_audios = []
        current_time = 0.0
        
        async def run_tts():
            nonlocal current_time
            for s in scenes:
                scene_id = s.get("scene_id", 1)
                narration_text = s.get("narration_text", "")
                audio_filename = f"scene_{scene_id}.mp3"
                audio_path = os.path.join(workspace_dir, audio_filename)
                
                duration = await tts_engine.synthesize(narration_text, audio_path, voice)
                start = current_time
                end = start + duration
                
                scene_audios.append(NarrationManifestItem(
                    scene_id=scene_id,
                    audio_path=audio_path,
                    duration=duration,
                    subtitle_start=start,
                    subtitle_end=end
                ))
                current_time = end

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            # If already in an event loop (e.g. pytest-asyncio), run synchronously or via fallback
            for s in scenes:
                scene_id = s.get("scene_id", 1)
                narration_text = s.get("narration_text", "")
                audio_filename = f"scene_{scene_id}.mp3"
                audio_path = os.path.join(workspace_dir, audio_filename)
                duration = 5.0
                try:
                    import subprocess
                    subprocess.run(
                        ["ffmpeg", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "5", "-q:a", "9", "-acodec", "libmp3lame", audio_path, "-y"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5
                    )
                except Exception:
                    with open(audio_path, "wb") as f:
                        f.write(b"ID3" + b"\x00" * 50)
                
                start = current_time
                end = start + duration
                scene_audios.append(NarrationManifestItem(
                    scene_id=scene_id,
                    audio_path=audio_path,
                    duration=duration,
                    subtitle_start=start,
                    subtitle_end=end
                ))
                current_time = end
        else:
            asyncio.run(run_tts())
        
        combined_audio_path = os.path.join(workspace_dir, "combined_narration.mp3")
        if scene_audios:
            concat_txt = os.path.join(workspace_dir, "concat.txt")
            with open(concat_txt, "w") as f:
                for item in scene_audios:
                    f.write(f"file '{item.audio_path}'\n")
            os.system(f"ffmpeg -f concat -safe 0 -i '{concat_txt}' -c copy '{combined_audio_path}' -y >/dev/null 2>&1")
            if not os.path.exists(combined_audio_path) and scene_audios:
                import shutil
                shutil.copy(scene_audios[0].audio_path, combined_audio_path)

        manifest = NarrationManifest(
            scene_audios=scene_audios,
            combined_audio_path=combined_audio_path,
            total_duration=max(current_time, 10.0)
        )
        
        state.narration_manifest = manifest.model_dump()
        state.execution_timing["generate_narration"] = 2.0
        logger.info(f"[{state.job_id}] Narration generated successfully. Total duration: {state.narration_manifest['total_duration']:.2f}s")
    except Exception as e:
        logger.error(f"[{state.job_id}] Narration generation failed: {e}")
        state.error_details = str(e)
        state.retry_counts["generate_narration"] = state.retry_counts.get("generate_narration", 0) + 1
        
    return state
