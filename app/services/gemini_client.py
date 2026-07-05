from __future__ import annotations

import json
import re
from typing import Any

from google import genai

from app.config import Settings
from app.models import StoryItem, StoryRequest


def _parse_json_payload(text: str) -> Any:
    cleaned = text.strip()
    match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if match:
        cleaned = match.group(1).strip()
    return json.loads(cleaned)


def fetch_major_stories(settings: Settings, request: StoryRequest, memory_context: str) -> list[StoryItem]:
    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = f"""
You are producing a daily news briefing.
Return strict JSON only.

Requirements:
- Topic buckets: {", ".join(request.topics)}
- Story count: {request.max_stories}
- Each story must include: title, summary, topic, source_name, source_url, reference_urls
- Prefer major, timely, factual items with reputable reference URLs.
- Audience focus: European citizens.
- Prioritize stories by direct relevance and impact for people living in Europe (policy, economy, security, energy, technology, markets, mobility, regulation, cross-border effects).
- Deprioritize stories that are mainly domestic to non-European countries when European impact is weak or absent.
- If a globally important event is included, explain the European angle in the summary.
- Keep URLs publicly accessible and suitable for screenshot capture.
- Do not repeat stories already covered unless there is a clear update.
- When a story is a follow-up, make it a material update and mention the relation in the summary.
- Related topics are allowed if they explain new consequences, reactions, or next steps.

{memory_context}

JSON shape:
{{
  "stories": [
    {{
      "title": "...",
      "summary": "...",
      "topic": "...",
      "source_name": "...",
      "source_url": "https://...",
      "reference_urls": ["https://...", "https://..."]
    }}
  ]
}}
""".strip()

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config={"temperature": 0.2, "response_mime_type": "application/json"},
    )
    payload = _parse_json_payload(response.text or "{}")
    stories: list[StoryItem] = []
    for raw_story in payload.get("stories", [])[: request.max_stories]:
        stories.append(
            StoryItem(
                title=raw_story["title"],
                summary=raw_story["summary"],
                topic=raw_story.get("topic", "general"),
                source_name=raw_story.get("source_name", ""),
                source_url=raw_story.get("source_url"),
                reference_urls=raw_story.get("reference_urls", []),
            )
        )
    return stories


def fetch_topic_of_the_day(settings: Settings, request: StoryRequest, memory_context: str, topic: str | None = None) -> StoryItem:
    client = genai.Client(api_key=settings.gemini_api_key)
    topic_instruction = f"Focus specifically on: {topic}." if topic else ""
    prompt = f"""
You are a trending-content curator for YouTube Shorts.
Your job is to find the single most compelling, interesting topic of the day
from the following areas: {", ".join(request.topics)}.
{topic_instruction}

Return strict JSON only.

Requirements:
- Pick ONE topic that would make the most engaging YouTube Short.
- It must be timely, surprising, and have high "wow factor" — something people would want to share.
- Prefer stories with a clear visual element (charts, maps, product shots, data visualizations).
- Include 2-3 reference URLs for images and source material.
- The summary should explain WHY this is interesting and surprising, in a hook-driven way.
- Think: what would make someone stop scrolling and watch a 30-second Short?

{memory_context}

JSON shape:
{{
  "story": {{
    "title": "A clear, factual headline about the topic",
    "summary": "A compelling summary that explains why this is interesting right now (2-3 sentences, hook-driven)",
    "topic": "tech or geopolitics or finance or crypto",
    "source_name": "name of the primary source",
    "source_url": "https://...",
    "reference_urls": ["https://...", "https://..."]
  }}
}}
""".strip()

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config={"temperature": 0.4, "response_mime_type": "application/json"},
    )
    payload = _parse_json_payload(response.text or "{}")
    raw = payload.get("story", {})
    return StoryItem(
        title=raw.get("title", "Topic of the Day"),
        summary=raw.get("summary", ""),
        topic=raw.get("topic", "tech"),
        source_name=raw.get("source_name", ""),
        source_url=raw.get("source_url"),
        reference_urls=raw.get("reference_urls", []),
    )


def generate_shorts_title(settings: Settings, story: StoryItem) -> str:
    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = f"""
You are a YouTube Shorts title expert.
Write ONE punchy, clickable YouTube Shorts title for the following story.
Return plain text only (no markdown, no quotes).

Requirements:
- Max 60 characters.
- Must make people want to click and watch.
- Use curiosity gaps, bold claims, or surprising facts.
- DO NOT use ALL CAPS.
- DO NOT use emoji.
- Sound natural and exciting, not spammy.
- Include the key hook — what makes this story surprising or important.

Topic: {story.topic}
Story summary: {story.summary}
""".strip()

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config={"temperature": 0.5},
    )

    candidate = (response.text or "").strip().strip('"')
    if not candidate or len(candidate) > 60:
        return (candidate[:57] + "...") if candidate else story.title[:57] + "..."
    return candidate


def shorten_headline_for_video(
    settings: Settings,
    headline: str,
    topic: str,
    summary: str,
    max_chars: int = 95,
) -> str:
    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = f"""
You rewrite news headlines for on-screen video overlays.
Return plain text only (no markdown, no quotes).

Requirements:
- Keep factual meaning unchanged.
- Keep it punchy and clear.
- No clickbait.
- Max length: {max_chars} characters.
- Topic context: {topic}

Original headline: {headline}
Story summary: {summary}
""".strip()

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config={"temperature": 0.1},
    )

    candidate = (response.text or "").strip().strip('"')
    if not candidate:
        return headline[:max_chars].rstrip()
    if len(candidate) > max_chars:
        return candidate[: max_chars - 1].rstrip() + "…"
    return candidate
