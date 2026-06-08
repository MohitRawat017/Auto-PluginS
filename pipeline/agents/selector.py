import json
from typing import Any


SCORE_WEIGHTS = {
    "gap_clarity": 0.30,
    "differentiation_potential": 0.25,
    "monetization_fit": 0.25,
    "build_confidence": 0.20,
}


def score_idea(
    *,
    client: Any,
    idea: dict[str, Any],
    enrichment: dict[str, Any],
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    system_prompt = (
        "You are a product opportunity analyst for Figma plugins. Score the idea "
        "across four dimensions from 1-10. Be critical; scores above 8 should be "
        "rare. Return ONLY valid JSON with keys: gap_clarity, "
        "differentiation_potential, monetization_fit, build_confidence, "
        "weighted_score. Each dimension must contain score and reason."
    )
    user_prompt = (
        f"Plugin idea: {idea.get('name', '')}\n"
        f"Description: {str(idea.get('description', ''))[:400]}\n"
        f"Category: {idea.get('category', '')}\n"
        f"Phase 1 score: {idea.get('combined_score', 0)}\n"
        f"Phase 1 opportunity note: {idea.get('opportunity_note', '')}\n"
        f"Pain points: {enrichment.get('pain_points', [])}\n"
        f"Missing features: {enrichment.get('missing_features', [])}\n"
        f"Competitor weaknesses: {enrichment.get('competitor_weaknesses', [])}\n"
        "Score this idea."
    )
    data = _chat_json(
        client=client,
        model=model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )

    scores = {}
    for key in SCORE_WEIGHTS:
        item = data.get(key) if isinstance(data.get(key), dict) else {}
        scores[key] = {
            "score": _clamp_score(item.get("score")),
            "reason": str(item.get("reason") or ""),
        }

    scores["weighted_score"] = round(
        sum(scores[key]["score"] * SCORE_WEIGHTS[key] for key in SCORE_WEIGHTS),
        2,
    )
    return scores


def select_winner(
    *,
    client: Any,
    scored_ideas: list[dict[str, Any]],
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    if len(scored_ideas) == 1:
        return {
            "selected": scored_ideas[0]["name"],
            "reason": "Only one idea passed filtering and scoring.",
        }

    compact_scores = [
        {
            "name": item["name"],
            "weighted_score": item["phase2_score"],
            "scores": item["phase2_scores"],
        }
        for item in scored_ideas
    ]
    data = _chat_json(
        client=client,
        model=model,
        max_tokens=max_tokens,
        messages=[
            {
                "role": "system",
                "content": (
                    "Pick the single best Figma plugin opportunity from the "
                    "scored options. Return ONLY JSON with selected and reason."
                ),
            },
            {"role": "user", "content": json.dumps(compact_scores)},
        ],
    )
    selected = str(data.get("selected") or "")
    names = {item["name"] for item in scored_ideas}
    if selected not in names:
        selected = max(scored_ideas, key=lambda item: item["phase2_score"])["name"]
    return {
        "selected": selected,
        "reason": str(data.get("reason") or "Highest weighted score."),
    }


def build_brief(
    *,
    client: Any,
    selected_idea: dict[str, Any],
    enrichment: dict[str, Any],
    selection_reason: str,
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    data = _chat_json(
        client=client,
        model=model,
        max_tokens=max_tokens,
        messages=[
            {
                "role": "system",
                "content": (
                    "Create a concise pre-PRD brief for a Figma plugin. Return "
                    "ONLY JSON with target_user, problem_statement, key_features, "
                    "differentiation_angle, monetization_hypothesis, build_scope."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "idea": {
                            "name": selected_idea.get("name"),
                            "description": str(selected_idea.get("description") or "")[:400],
                            "category": selected_idea.get("category"),
                            "opportunity_note": selected_idea.get("opportunity_note"),
                            "target_user": selected_idea.get("target_user"),
                            "problem_statement": selected_idea.get("problem_statement"),
                            "key_features": selected_idea.get("key_features"),
                            "differentiation_angle": selected_idea.get("differentiation_angle"),
                        },
                        "enrichment": enrichment,
                        "selection_reason": selection_reason,
                    },
                    ensure_ascii=False,
                ),
            },
        ],
    )
    return {
        "target_user": _text_or_existing(
            data.get("target_user"),
            selected_idea.get("target_user"),
            "Figma users",
        ),
        "problem_statement": _text_or_existing(
            data.get("problem_statement"),
            selected_idea.get("problem_statement"),
            "The selected workflow has enough demand to justify further product discovery.",
        ),
        "key_features": _string_list(
            data.get("key_features") or selected_idea.get("key_features"),
            limit=6,
        ),
        "differentiation_angle": _text_or_existing(
            data.get("differentiation_angle"),
            selected_idea.get("differentiation_angle"),
            "Focus on a narrower, easier v1 than the incumbent plugin.",
        ),
        "monetization_hypothesis": str(data.get("monetization_hypothesis") or ""),
        "build_scope": str(data.get("build_scope") or ""),
    }


def _chat_json(
    *,
    client: Any,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
) -> dict[str, Any]:
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=max_tokens,
    )
    return json.loads(response.choices[0].message.content)


def _clamp_score(value: Any) -> int:
    try:
        score = int(value)
    except (TypeError, ValueError):
        score = 1
    return max(1, min(score, 10))


def _text_or_existing(value: Any, existing: Any, fallback: str) -> str:
    text = str(value or existing or "").strip()
    return text or fallback


def _string_list(value: Any, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]
