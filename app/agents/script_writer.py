"""Script Writing Agent with a hard guard against unsupported numbers."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.base import BaseAgent
from app.schemas import (
    FactCheckOutput,
    JobInput,
    ResearchOutput,
    ScriptDraft,
    ScriptOutput,
    ScriptSection,
)
from app.utils.retry import ValidationError

logger = logging.getLogger(__name__)
_NUMERIC_SENTENCE = re.compile(r"[^.!?]*\b\d[\d,.]*\s*(?:%|percent|million|billion|trillion|thousand|k|bn|m)?\b[^.!?]*[.!?]?", re.I)
_MARKDOWN = re.compile(r"[*_`#>\[\]]+")


def _clean(text: str, limit: int = 4000) -> str:
    text = _MARKDOWN.sub("", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


class ScriptWriterAgent(BaseAgent):
    name = "script"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not state.get("research") or not state.get("fact_check"):
            raise ValidationError("Research/fact-check artifacts are missing", stage="script")
        research = ResearchOutput.model_validate(state["research"])
        fact_check = FactCheckOutput.model_validate(state["fact_check"])
        known_source_ids = {source.id for source in research.sources}
        supported_sources = {
            sid for claim in fact_check.claims if claim.status == "supported" for sid in claim.source_ids
        }
        warnings: list[str] = []
        context = {
            "topic": research.topic,
            "style": job_input.content_style,
            "language": job_input.language,
            "target_seconds": job_input.target_seconds,
            "target_words": int(job_input.target_seconds * 2.4),
            "notes": job_input.notes,
            "research_summary": research.summary,
            "uncertainties": research.uncertainties,
            "claims": [
                {
                    "id": claim.id,
                    "statement": claim.statement,
                    "status": claim.status,
                    "source_ids": claim.source_ids,
                    "numeric": claim.numeric,
                    "confidence": claim.confidence,
                }
                for claim in fact_check.claims
            ],
            "supported_claim_ids": [claim.id for claim in fact_check.claims if claim.status == "supported"],
        }
        result = await self.call_llm(
            kind="script",
            context=context,
            schema=ScriptDraft,
            stage="script",
        )
        draft = ScriptDraft.model_validate(result.data)
        sections: list[ScriptSection] = []
        removed_sentences = 0
        for index, section in enumerate(draft.sections, start=1):
            narration = _clean(section.narration)
            section_source_ids = [sid for sid in section.source_ids if sid in known_source_ids]
            if narration and not (set(section_source_ids) & supported_sources):
                sentences = re.split(r"(?<=[.!?])\s+", narration)
                kept = []
                for sentence in sentences:
                    if _NUMERIC_SENTENCE.search(sentence):
                        removed_sentences += 1
                        continue
                    kept.append(sentence)
                if kept:
                    narration = " ".join(kept)
            if len(narration) < 40:
                narration = (
                    f"This section explains {section.heading.strip()} through the mechanism, "
                    "the trade-offs, and a concrete example rather than unverified figures."
                )
            sections.append(
                ScriptSection(
                    id=f"section_{index:02d}",
                    heading=_clean(section.heading, 120),
                    narration=narration[:4000],
                    key_points=[
                        _clean(point, 90) for point in section.key_points if _clean(point, 90)
                    ][:6],
                    source_ids=section_source_ids[:8],
                    visual_hint=_clean(section.visual_hint, 300),
                )
            )
        if removed_sentences:
            warnings.append(
                f"Removed {removed_sentences} sentence(s) containing numbers that were not "
                "linked to supported sources."
            )
        if not sections:
            raise ValidationError("The script contains no usable sections", stage="script")
        word_count = sum(len(section.narration.split()) for section in sections) + len(
            draft.hook.split()
        ) + len(draft.conclusion.split())
        output = ScriptOutput(
            job_id=state["job_id"],
            title=_clean(draft.title, 150),
            hook=_clean(draft.hook, 800),
            sections=sections,
            conclusion=_clean(draft.conclusion, 1200),
            cta=_clean(draft.cta, 400),
            target_duration_seconds=job_input.target_seconds,
            word_count=word_count,
            verified_claim_ids=[claim.id for claim in fact_check.claims if claim.status == "supported"],
        )
        estimated_seconds = round(word_count / 2.4, 1)
        if estimated_seconds < job_input.target_seconds * 0.55:
            warnings.append(
                f"Script is shorter than requested (~{estimated_seconds:.0f}s vs "
                f"{job_input.target_seconds}s); rendering will be faster."
            )
        self.save_artifact(state, "production", "script.json", output.model_dump(mode="json"))
        logger.info(
            "Script complete: title=%r, %s sections, %s words",
            output.title,
            len(output.sections),
            output.word_count,
        )
        return {
            "script": output.model_dump(mode="json"),
            "usage": [self.usage_event(result, "script")],
            "warnings": warnings,
        }
