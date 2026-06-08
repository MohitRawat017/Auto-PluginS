import json
import re
from typing import Any


def match_figma_api(
    key_features: list[str],
    patterns: list[dict[str, Any]],
    min_keyword_overlap: int = 1,
) -> tuple[list[str], list[str]]:
    """
    Match key_features against figma_api_reference patterns using keyword overlap.
    Returns (matched_pattern_names, deduplicated_api_methods).
    """
    matched_patterns: list[str] = []
    api_methods: list[str] = []
    seen: set[str] = set()

    feature_words = set(
        word.lower()
        for feature in key_features
        for word in re.findall(r"\b\w+\b", feature)
    )

    for entry in patterns:
        pattern_keywords = {str(k).lower() for k in entry.get("keywords", [])}
        if len(feature_words & pattern_keywords) >= min_keyword_overlap:
            matched_patterns.append(str(entry["pattern"]))
            for method in entry.get("api_methods", []):
                if method not in seen:
                    seen.add(method)
                    api_methods.append(method)

    return matched_patterns, api_methods


def generate_prd(
    *,
    client: Any,
    idea: dict[str, Any],
    api_methods: list[str],
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    """
    One LLM call. Returns parsed JSON with prd_markdown field.
    Raises ValueError if response is not valid JSON or missing required keys.
    """
    system_prompt = (
        "You are a senior product manager writing a PRD for a Figma plugin. "
        "Write clearly and concisely — a developer should read this in under 2 minutes "
        "with zero ambiguity about what to build.\n\n"
        "Rules:\n"
        "- Be specific. No vague language like 'intuitive UI' or 'seamless experience'\n"
        "- Every feature must have a priority level: P0, P1, or P2\n"
        "- Acceptance criteria must be testable — written as pass/fail conditions\n"
        "- Out of scope section must be explicit\n"
        "- No filler, no repetition\n\n"
        "Respond ONLY with valid JSON in exactly this structure:\n"
        "{\n"
        '  "plugin_name": "string",\n'
        '  "problem": "string",\n'
        '  "target_user": "string",\n'
        '  "features": {\n'
        '    "p0": [{"name": "string", "description": "string"}],\n'
        '    "p1": [{"name": "string", "description": "string"}],\n'
        '    "p2": [{"name": "string", "description": "string"}]\n'
        "  },\n"
        '  "acceptance_criteria": ["string"],\n'
        '  "figma_api_surface": ["string"],\n'
        '  "out_of_scope": [{"item": "string", "reason": "string"}],\n'
        '  "build_notes": ["string"],\n'
        '  "prd_markdown": "string"\n'
        "}\n\n"
        "prd_markdown must contain the full PRD as a markdown string with these sections:\n"
        "# PRD — [Plugin Name]\n"
        "## Problem\n## Target User\n## Features\n"
        "## Acceptance Criteria\n## Figma API Surface\n"
        "## Out of Scope — V1\n## Build Notes"
    )

    user_prompt = (
        f"Plugin name: {idea.get('name', '')}\n"
        f"Problem statement: {idea.get('problem_statement', '')}\n"
        f"Target user: {idea.get('target_user', '')}\n"
        f"Key features: {idea.get('key_features', [])}\n"
        f"Differentiation angle: {idea.get('differentiation_angle', '')}\n"
        f"Monetization hypothesis: {idea.get('monetization_hypothesis', '')}\n"
        f"Build scope: {idea.get('build_scope', '')}\n"
        f"User pain points: {idea.get('pain_points', [])}\n"
        f"Missing features users want: {idea.get('missing_features', [])}\n"
        f"Figma API methods needed: {api_methods}\n\n"
        "Write the PRD now."
    )

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=max_tokens,
    )

    raw = response.choices[0].message.content
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM returned invalid JSON: {exc}") from exc

    required = {"plugin_name", "problem", "target_user", "features",
                "acceptance_criteria", "figma_api_surface", "out_of_scope",
                "build_notes", "prd_markdown"}
    missing = required - data.keys()
    if missing:
        raise ValueError(f"LLM response missing keys: {missing}")

    usage = response.usage
    return data, {
        "input": getattr(usage, "prompt_tokens", 0),
        "output": getattr(usage, "completion_tokens", 0),
    }
