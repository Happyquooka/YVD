"""Fact Verification Agent with mechanical source-presence enforcement."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.base import BaseAgent
from app.schemas import Claim, FactCheckOutput, FactCheckReview, JobInput, ResearchOutput
from app.utils.retry import ValidationError

logger = logging.getLogger(__name__)
_NUMERIC = re.compile(r"\b\d[\d,.]*\s*(?:%|percent|million|billion|trillion|thousand|k|bn|m)?\b", re.I)


class FactCheckerAgent(BaseAgent):
    name = "fact_check"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        job_input = JobInput.model_validate(state["input"])
        if not state.get("research"):
            raise ValidationError("Research artifact is missing", stage="fact_check")
        research = ResearchOutput.model_validate(state["research"])
        source_ids = {source.id for source in research.sources}
        claims = [
            Claim(
                id=f"claim_{index:03d}",
                statement=finding.statement,
                finding_ids=[finding.id],
                source_ids=[sid for sid in finding.source_ids if sid in source_ids],
                numeric=bool(finding.numeric or _NUMERIC.search(finding.statement)),
                status="uncertain",
                confidence=0.0,
                rationale="Not yet reviewed",
            )
            for index, finding in enumerate(research.findings, start=1)
        ]
        context = {
            "topic": research.topic,
            "claims": [
                {
                    **claim.model_dump(mode="json"),
                    "finding_details": next(
                        (f.details for f in research.findings if f.id in claim.finding_ids), ""
                    ),
                }
                for claim in claims
            ],
            "sources": [
                {
                    "id": source.id,
                    "title": source.title,
                    "url": source.url,
                    "snippet": source.snippet,
                    "retrieved_at": source.retrieved_at,
                }
                for source in research.sources
            ],
            "strict": job_input.fact_check_strict,
        }
        result = await self.call_llm(
            kind="fact_check",
            context=context,
            schema=FactCheckReview,
            stage="fact_check",
        )
        review = FactCheckReview.model_validate(result.data)
        reviews = {item.claim_id: item for item in review.claims}
        warnings: list[str] = []
        merged: list[Claim] = []
        for claim in claims:
            assessment = reviews.get(claim.id)
            if assessment is None:
                merged.append(
                    claim.model_copy(
                        update={
                            "status": "uncertain",
                            "confidence": 0.0,
                            "rationale": "The verifier did not review this claim.",
                        }
                    )
                )
                continue
            valid_sources = [sid for sid in assessment.source_ids if sid in source_ids]
            # Mechanical guard: the model cannot mark anything supported without
            # a real retrieved source, and numbers require source support.
            if not claim.source_ids:
                status = "unsupported" if claim.numeric else "uncertain"
                confidence = min(assessment.confidence, 0.25)
                rationale = (
                    "No retrieved source is linked to this claim, so it cannot be treated "
                    "as supported."
                )
            elif assessment.status == "supported":
                status = "supported"
                confidence = min(max(assessment.confidence, 0.4), 0.8)
                rationale = assessment.rationale
            elif assessment.status == "unsupported":
                status = "unsupported"
                confidence = min(assessment.confidence, 0.35)
                rationale = assessment.rationale
            else:
                status = "uncertain"
                confidence = min(assessment.confidence, 0.45)
                rationale = assessment.rationale
            merged.append(
                claim.model_copy(
                    update={
                        "status": status,
                        "confidence": round(confidence, 2),
                        "rationale": rationale[:500],
                        "source_ids": list(dict.fromkeys(claim.source_ids + valid_sources))[:6],
                    }
                )
            )
        supported = [claim for claim in merged if claim.status == "supported"]
        unsupported = [claim for claim in merged if claim.status == "unsupported"]
        unverified = [claim for claim in merged if claim.status == "uncertain"]
        if not supported:
            warnings.append(
                "No claims were supported by retrieved sources. The script will be conceptual, "
                "without factual or numerical assertions."
            )
        if unsupported:
            warnings.append(
                f"{len(unsupported)} claim(s) were unsupported and will not be used as facts."
            )
        output = FactCheckOutput(
            job_id=state["job_id"],
            claims=merged,
            supported_count=len(supported),
            unsupported_count=len(unsupported),
            unverified_count=len(unverified),
            notes=[item[:400] for item in review.notes][:10],
            strict=job_input.fact_check_strict,
        )
        self.save_artifact(state, "research", "fact_check.json", output.model_dump(mode="json"))
        logger.info(
            "Fact check complete: %s supported, %s unsupported, %s uncertain",
            len(supported),
            len(unsupported),
            len(unverified),
        )
        return {
            "fact_check": output.model_dump(mode="json"),
            "usage": [self.usage_event(result, "fact_check")],
            "warnings": warnings,
        }
