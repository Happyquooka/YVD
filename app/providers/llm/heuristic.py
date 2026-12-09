"""Deterministic offline LLM.

This provider is deliberately *not* an AI model. It is a rule-based writer used
when no remote LLM key is configured and for tests. It never calls a paid service,
and every report clearly labels its output as offline/heuristic.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.providers.llm.base import BaseLLM, usage_dict

_NUMERIC = re.compile(r"\b\d[\d,.]*\s*(?:%|percent|million|billion|trillion|thousand|bn|m|k)?\b", re.I)


def _first_sentence(text: str, limit: int = 320) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return ""
    match = re.search(r"(?<=[.!?])\s+", text)
    sentence = text[: match.start()] if match else text
    return sentence[:limit].strip()


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", text or "")


def _chunk_sentences(text: str, max_words: int = 48) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text.strip()))
    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in parts:
        length = len(_words(sentence))
        if current and count + length > max_words:
            chunks.append(" ".join(current).strip())
            current, count = [], 0
        current.append(sentence)
        count += length
    if current:
        chunks.append(" ".join(current).strip())
    # Hard-split pathological sentences.
    output: list[str] = []
    for chunk in chunks:
        words = chunk.split()
        while len(words) > max_words * 2:
            output.append(" ".join(words[:max_words]))
            words = words[max_words:]
        if words:
            output.append(" ".join(words))
    return [c for c in output if len(c) > 20]


class HeuristicLLM(BaseLLM):
    provider = "heuristic"
    model = "offline-rule-based-v1"

    def __init__(self) -> None:
        super().__init__(max_attempts=1)

    async def _invoke(self, *, system: str, prompt: str, kind: str) -> tuple[str, dict[str, Any]]:
        # Context is passed inside the prompt as a JSON block by BaseAgent.
        context = self._context_from_prompt(prompt)
        builder = {
            "research_synthesis": self._research,
            "fact_check": self._fact_check,
            "script": self._script,
            "storyboard": self._storyboard,
            "visual_plan": self._visual_plan,
        }.get(kind)
        if builder is None:
            raise ValueError(f"HeuristicLLM does not support kind={kind!r}")
        payload = builder(context)
        usage = usage_dict(
            provider=self.provider,
            model=self.model,
            prompt_tokens=0,
            output_tokens=0,
            note="offline heuristic output (no model tokens used)",
        )
        return json.dumps(payload, ensure_ascii=False), usage

    @staticmethod
    def _context_from_prompt(prompt: str) -> dict[str, Any]:
        marker = "CONTEXT_JSON:"
        if marker not in prompt:
            return {}
        raw = prompt.split(marker, 1)[1].strip()
        start = raw.find("{")
        if start == -1:
            return {}
        depth = 0
        for index, char in enumerate(raw[start:], start=start):
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(raw[start : index + 1])
                    except json.JSONDecodeError:
                        return {}
        return {}

    # ------------------------------------------------------------------
    def _research(self, context: dict[str, Any]) -> dict[str, Any]:
        topic = context.get("topic", "the topic")
        sources = context.get("sources") or []
        findings: list[dict[str, Any]] = []
        for source in sources[:8]:
            snippet = source.get("snippet") or source.get("title") or ""
            statement = _first_sentence(snippet, 280) or source.get("title") or topic
            findings.append(
                {
                    "statement": f"{source.get('title', 'Source')}: {statement}"[:400],
                    "details": (snippet or statement)[:1200],
                    "source_ids": [source.get("id")],
                    "importance": "high" if len(findings) < 3 else "medium",
                    "numeric": bool(_NUMERIC.search(snippet)),
                }
            )
        if not findings:
            findings = [
                {
                    "statement": f"{topic} is best understood by separating its core ideas from common misconceptions.",
                    "details": "No live search source was available. This is a conceptual framing, not a cited fact.",
                    "source_ids": [],
                    "importance": "high",
                    "numeric": False,
                },
                {
                    "statement": f"Practical examples make {topic} easier to reason about than abstract definitions alone.",
                    "details": "Explain the mechanism, then walk through a concrete scenario.",
                    "source_ids": [],
                    "importance": "medium",
                    "numeric": False,
                },
                {
                    "statement": f"The main trade-offs around {topic} depend on context, constraints, and goals.",
                    "details": "Compare alternatives on cost, risk, and applicability.",
                    "source_ids": [],
                    "importance": "medium",
                    "numeric": False,
                },
            ]
        summary = context.get("topic", "") + (
            ": a source-grounded overview assembled in offline mode."
            if sources
            else ": a conceptual overview assembled without live search."
        )
        return {
            "summary": summary[:1500],
            "findings": findings,
            "uncertainties": []
            if sources
            else ["No search provider was available; statements are conceptual and unverified."],
        }

    def _fact_check(self, context: dict[str, Any]) -> dict[str, Any]:
        claims = []
        for claim in context.get("claims", []):
            has_source = bool(claim.get("source_ids"))
            numeric = bool(claim.get("numeric"))
            if has_source and (not numeric or claim.get("source_ids")):
                status = "supported"
                confidence = 0.65
                rationale = "Linked to a retrieved source. Review the source before publishing."
            elif numeric:
                status = "unsupported"
                confidence = 0.15
                rationale = "Numerical claim without a directly linked source."
            else:
                status = "uncertain"
                confidence = 0.3
                rationale = "No live source supports this statement; it may only be used as explanation."
            claims.append(
                {
                    "claim_id": claim.get("id"),
                    "status": status,
                    "confidence": confidence,
                    "rationale": rationale,
                    "source_ids": claim.get("source_ids", []),
                }
            )
        return {
            "claims": claims,
            "notes": [
                "Offline heuristic verification: source presence is checked mechanically; "
                "semantic support is not proven."
            ],
        }

    @staticmethod
    def _topic_phrase(topic: str) -> str:
        return topic.strip().rstrip(".")

    def _section_text(
        self, topic: str, claim: dict[str, Any], position: int, total: int
    ) -> str:
        statement = (claim.get("statement") or "").strip()
        details = (claim.get("details") or "").strip()
        if not statement:
            statement = f"An important aspect of {topic}."
        lead = [
            f"Let's begin with the central idea. {statement}",
            f"Next, consider how this works in practice. {statement}",
            f"Building on that, another useful angle is this. {statement}",
            f"To connect the pieces, look at the underlying mechanism. {statement}",
            f"Finally, step back and look at the wider picture. {statement}",
        ][position % 5]
        body = f" {details}" if details and details.lower() not in statement.lower() else ""
        bridge = (
            " The key is to focus on the mechanism rather than memorising terminology."
            if position % 2 == 0
            else " A concrete example makes the trade-off easier to see."
        )
        tail = (
            f" That distinction matters when you apply {topic} to a real decision."
            if position == total - 1
            else ""
        )
        return f"{lead}{body}{bridge}{tail}"[:4000]

    def _script(self, context: dict[str, Any]) -> dict[str, Any]:
        topic = self._topic_phrase(context.get("topic", "this topic"))
        claims = context.get("claims") or []
        supported = [c for c in claims if c.get("status") == "supported"]
        usable = supported or claims[:6]
        if not usable:
            usable = [
                {
                    "id": f"claim_offline_{i}",
                    "statement": f"{topic} can be explained through a small set of connected ideas.",
                    "details": "",
                    "source_ids": [],
                    "numeric": False,
                    "status": "uncertain",
                }
                for i in range(1, 5)
            ]
        target_words = max(220, int(int(context.get("target_seconds", 300)) * 2.35))
        section_budget = max(3, min(8, len(usable)))
        buckets: list[list[dict[str, Any]]] = [[] for _ in range(section_budget)]
        for index, claim in enumerate(usable):
            buckets[index % section_budget].append(claim)
        sections = []
        for index, bucket in enumerate(buckets, start=1):
            heading = (
                "The core idea"
                if index == 1
                else "How it works in practice"
                if index == 2
                else "Trade-offs and context"
                if index == 3
                else f"Key perspective {index}"
            )
            narration = " ".join(
                self._section_text(topic, claim, i, len(bucket))
                for i, claim in enumerate(bucket)
            )
            sections.append(
                {
                    "heading": heading,
                    "narration": narration,
                    "key_points": [c.get("statement", "")[:110] for c in bucket[:3] if c.get("statement")],
                    "source_ids": sorted({sid for c in bucket for sid in c.get("source_ids", [])}),
                    "visual_hint": "diagram" if index % 3 == 1 else "animated typography",
                }
            )
        total_words = sum(len(_words(s["narration"])) for s in sections)
        filler_index = 0
        fillers = [
            "The useful mental model is a loop: observe, explain, test, and refine.",
            "Notice that the trade-offs shift when the constraints change.",
            "This is why a simple example is often more informative than a broad definition.",
            "Keep the mechanism in mind; it is more durable than a list of isolated facts.",
            "The same reasoning applies when you compare alternatives in a real setting.",
        ]
        while total_words < target_words and filler_index < 40:
            section = sections[filler_index % len(sections)]
            section["narration"] += " " + fillers[filler_index % len(fillers)]
            total_words += len(_words(fillers[filler_index % len(fillers)]))
            filler_index += 1
        title = topic[:1].upper() + topic[1:140]
        return {
            "title": title,
            "hook": (
                f"What actually matters about {topic}? Not the buzzwords, but the mechanism, "
                "the trade-offs, and the evidence behind them."
            ),
            "sections": sections,
            "conclusion": (
                f"To summarise, {topic} becomes much easier to use once you separate the core "
                "mechanism from surface terminology. Keep the trade-offs in view, and test ideas "
                "against concrete examples."
            ),
            "cta": "If this breakdown helped, subscribe for more evidence-first explainers.",
        }

    def _storyboard(self, context: dict[str, Any]) -> dict[str, Any]:
        topic = self._topic_phrase(context.get("topic", "this topic"))
        script = context.get("script") or {}
        target_scene = float(context.get("scene_target_seconds", 16) or 16)
        scenes: list[dict[str, Any]] = []
        full_text = (script.get("hook") or "") + " " + " ".join(
            s.get("narration", "") for s in script.get("sections", [])
        )
        for section in script.get("sections", []):
            key_points = section.get("key_points") or []
            for chunk_index, chunk in enumerate(_chunk_sentences(section.get("narration", ""), 52)):
                words = len(_words(chunk))
                duration = max(4.0, min(32.0, round(words / 2.35 + 0.9, 1)))
                if duration > target_scene * 1.6:
                    duration = target_scene * 1.6
                title_phrase = (key_points[0] if key_points else section.get("heading", topic))[:80]
                on_screen = [title_phrase]
                if key_points:
                    on_screen.extend(kp[:80] for kp in key_points[1:][:2])
                if not on_screen:
                    on_screen = [topic[:80]]
                visual_hint = (section.get("visual_hint") or "").lower()
                visual_type = (
                    "chart"
                    if any(word in visual_hint for word in ("chart", "data", "stat"))
                    else "diagram"
                    if "diagram" in visual_hint
                    else "typography"
                )
                scenes.append(
                    {
                        "section_id": section.get("id", ""),
                        "narration": chunk,
                        "duration_seconds": duration,
                        "visual_description": (
                            f"Animated {visual_type} visual explaining '{title_phrase}' "
                            f"with a consistent dark theme and clear hierarchy."
                        ),
                        "animation_notes": "Reveal key points in sequence; keep motion subtle.",
                        "on_screen_text": on_screen,
                        "background": "theme",
                        "asset_queries": [topic] if visual_type in {"illustration", "footage"} else [],
                        "transition": "fade" if len(scenes) % 4 else "cut",
                        "source_ids": section.get("source_ids", []),
                        "visual_type_hint": visual_type,
                    }
                )
        if not scenes:
            scenes = [
                {
                    "section_id": "section_1",
                    "narration": full_text[:1000] or f"An introduction to {topic}.",
                    "duration_seconds": max(8.0, min(30.0, len(_words(full_text)) / 2.35 + 1)),
                    "visual_description": "Animated title and key points.",
                    "animation_notes": "Subtle staggered reveal.",
                    "on_screen_text": [topic[:80]],
                    "background": "theme",
                    "asset_queries": [],
                    "transition": "fade",
                    "source_ids": [],
                    "visual_type_hint": "typography",
                }
            ]
        return {"scenes": scenes[:70]}

    def _visual_plan(self, context: dict[str, Any]) -> dict[str, Any]:
        topic = context.get("topic", "the topic")
        scenes = context.get("scenes") or []
        motions = ["zoom_in", "pan_left", "zoom_out", "pan_right", "static"]
        planned = []
        for index, scene in enumerate(scenes):
            narration = scene.get("narration", "")
            on_screen = scene.get("on_screen_text") or []
            visual_type = scene.get("visual_type_hint", "typography")
            numbers = re.findall(r"\b\d[\d,.]*\s*(?:%|percent|million|billion|trillion|k|bn|m)?\b", narration, re.I)
            title = (on_screen[0] if on_screen else scene.get("visual_description") or topic)[:120]
            primitives: list[dict[str, Any]] = [{"type": "title", "text": title}]
            bullets = on_screen[1:] if len(on_screen) > 1 else on_screen
            if bullets:
                primitives.append({"type": "bullets", "items": bullets[:4]})
            if visual_type == "chart" and numbers:
                values = []
                for raw in numbers[:5]:
                    cleaned = re.sub(r"[^\d.]", "", raw.replace(",", ""))
                    try:
                        values.append(float(cleaned))
                    except ValueError:
                        continue
                if values:
                    primitives = [{"type": "title", "text": title}]
                    primitives.append({"type": "bar_chart", "values": values, "labels": [f"Item {i+1}" for i in range(len(values))]})
            elif visual_type == "diagram":
                primitives = [
                    {"type": "title", "text": title},
                    {"type": "bullets", "items": (on_screen[1:] or ["Core idea", "Mechanism", "Practical implication"])[:4]},
                ]
            elif visual_type == "animation" and numbers:
                primitives = [{"type": "stat", "text": numbers[0], "emphasis": title[:40]}]
            renderer = "manim" if visual_type in {"diagram", "animation"} else "programmatic"
            planned.append(
                {
                    "scene_id": scene.get("scene_id", f"scene_{index + 1:02d}"),
                    "visual_type": visual_type if visual_type in {"animation","diagram","chart","illustration","footage","typography"} else "typography",
                    "renderer": renderer,
                    "primitives": primitives[:5],
                    "motion": motions[index % len(motions)],
                    "asset_query": (scene.get("asset_queries") or [topic])[0] if visual_type in {"illustration", "footage"} else "",
                    "notes": "Maintain the shared theme, safe margins, and readable type.",
                }
            )
        return {
            "scenes": planned,
            "consistency_notes": [
                "One dark theme, one accent colour, consistent type scale.",
                "Avoid repeating the same layout in consecutive scenes.",
            ],
        }
