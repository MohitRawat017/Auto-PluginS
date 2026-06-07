import json
from typing import Any


EMPTY_ENRICHMENT = {
    "pain_points": [],
    "missing_features": [],
    "competitor_weaknesses": [],
    "demand_signals": "",
}


def enrich_idea(
    *,
    client: Any,
    idea: dict[str, Any],
    model: str,
    max_tokens: int,
    search_country: str | None = None,
) -> dict[str, Any]:
    prompt = (
        "Search the web for user complaints, missing features, and frustrations "
        "related to this Figma plugin category. Return ONLY a JSON object with "
        "keys: pain_points, missing_features, competitor_weaknesses, demand_signals."
    )
    query = (
        f"figma {idea.get('category', '')} {idea.get('name', '')} plugin "
        "complaints missing features problems 2024 2025"
    )
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": query},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": max_tokens,
        "compound_custom": {"tools": {"enabled_tools": ["web_search"]}},
    }
    if search_country:
        kwargs["search_settings"] = {"country": search_country}

    response = client.chat.completions.create(**kwargs)
    data = json.loads(response.choices[0].message.content)

    return {
        "pain_points": _string_list(data.get("pain_points"), limit=5),
        "missing_features": _string_list(data.get("missing_features"), limit=5),
        "competitor_weaknesses": _string_list(
            data.get("competitor_weaknesses"),
            limit=3,
        ),
        "demand_signals": str(data.get("demand_signals") or ""),
    }


def _string_list(value: Any, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]
