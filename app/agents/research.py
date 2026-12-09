"""Research Agent: retrieve sources and synthesise a cited brief."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.base import BaseAgent
from app.config import Settings
from app.providers.llm.base import BaseLLM
from app.providers.search.base import BaseSearchProvider
from app.schemas import Finding, JobInput, ResearchOutput, ResearchSynthesis, Source
from app.utils.retry import with_retries

logger = logging.getLogger(__name__)
_NUMERIC = re.compile(r"\b\d[\d,.]*\s*(?:%|percent|million|billion|trillion|thousand|k|bn|m)?\b", re.I)


class ResearchAgent(BaseAgent):
    name = "research"

    def __init__(self, settings: Settings, llm: BaseLLM, search: BaseSearchProvider) -> None:
        super().__init__(settings, llm)
        self.search = search

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        warnings: list[str] = []
        sources: list[Source] = []
        query = (
            f"{job_input.topic} {job_input.content_style} overview key concepts"
        )[:300]

        async def do_search(_attempt: int) -> list[Source]:
            return await self.search.search(
                query,
                max_results=self.settings.search_max_results,
                language=job_input.language,
            )

        try:
            sources = await with_retries(do_search, attempts=2, stage="research")
        except Exception as exc:  # graceful degradation to unsourced research
            logger.warning("Search failed: %s", exc)
            warnings.append(
                f"Search provider '{self.search.name}' was unavailable: "
                f"{type(exc).__name__}. Research is unsourced and will be treated as unverified."
            )

        if not sources:
            warnings.append(
                "No live sources were retrieved. The pipeline will avoid factual/numerical "
                "assertions and produce a clearly marked conceptual script."
            )

        context = {
            "topic": job_input.topic,
            "content_style": job_input.content_style,
            "language": job_input.language,
            "notes": job_input.notes,
            "sources": [source.model_dump(mode="json") for source in sources],
        }
        result = await self.call_llm(
            kind="research_synthesis",
            context=context,
            schema=ResearchSynthesis,
            stage="research",
        )
        synthesis = ResearchSynthesis.model_validate(result.data)
        known_ids = {source.id for source in sources}
        findings: list[Finding] = []
        dropped_citations = 0
        for index, draft in enumerate(synthesis.findings, start=1):
            valid_ids = [sid for sid in draft.source_ids if sid in known_ids]
            dropped_citations += len(draft.source_ids) - len(valid_ids)
            statement = draft.statement.strip()
            if len(statement) < 8:
                continue
            findings.append(
                Finding(
                    id=f"finding_{index:03d}",
                    statement=statement[:400],
                    details=draft.details.strip()[:1200],
                    source_ids=valid_ids[:6],
                    importance=draft.importance,
                    numeric=bool(draft.numeric or _NUMERIC.search(statement)),
                )
            )
        if dropped_citations:
            warnings.append(
                f"Dropped {dropped_citations} citation id(s) that did not match retrieved sources."
            )
        if not findings:
            findings = [
                Finding(
                    id="finding_001",
                    statement=f"{job_input.topic} is explained through core concepts and concrete examples.",
                    details="No source-supported findings were available.",
                    source_ids=[],
                    importance="medium",
                    numeric=False,
                )
            ]
            warnings.append("Research produced no usable findings; conceptual fallback applied.")

        output = ResearchOutput(
            job_id=state["job_id"],
            topic=job_input.topic,
            summary=synthesis.summary.strip()[:1500],
            findings=findings,
            sources=sources,
            uncertainties=[item.strip()[:300] for item in synthesis.uncertainties if item.strip()],
            search_available=bool(sources),
            provider=self.search.name,
            warnings=warnings,
        )
        self.save_artifact(state, "research", "research.json", output.model_dump(mode="json"))
        self.save_artifact(
            state,
            "research",
            "sources.json",
            {
                "job_id": state["job_id"],
                "query": query,
                "sources": [source.model_dump(mode="json") for source in sources],
            },
        )
        logger.info(
            "Research complete: %s sources, %s findings, search_available=%s",
            len(sources),
            len(findings),
            bool(sources),
        )
        return {
            "research": output.model_dump(mode="json"),
            "usage": [self.usage_event(result, "research")],
            "warnings": warnings,
        }
