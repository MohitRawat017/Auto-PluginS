import json
import re
from datetime import datetime, timezone
from typing import Any

_CATEGORY_MAP = {
    "productivity": "Productivity",
    "design": "Design",
    "developer": "Developer",
    "accessibility": "Accessibility",
    "plugin": "Productivity",
}

_PLACEHOLDER = "[NEEDS REVIEW]"


def generate_metadata(
    *,
    client: Any,
    prd: dict[str, Any],
    version: str,
    has_ui: bool,
    files: list[str],
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    """
    Build plugin_metadata.json.
    Structural fields assembled deterministically; descriptive fields via one LLM call.
    """
    base = _build_deterministic(prd, version, has_ui, files)
    descriptive = _llm_descriptive(client, prd, base, model, max_tokens)
    return {**base, **descriptive}


def generate_community_assets(
    prd: dict[str, Any],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic — no LLM. Builds community_assets.json with prompts for future phases."""
    name = prd.get("plugin_name", "")
    tagline = metadata.get("tagline", name)
    problem = prd.get("problem", "")
    features = [f.get("name", "") for f in prd.get("features", {}).get("p0", [])]

    icon_prompt = (
        f"A clean, minimal 128x128 icon for a Figma plugin called '{name}'. "
        f"{tagline}. Flat design, no text."
    )
    thumbnail_prompt = (
        f"A 1920x960 Figma Community plugin thumbnail for '{name}'. "
        f"Problem it solves: {problem}. "
        f"Key features: {', '.join(features[:3])}. "
        "Professional, clean UI mockup style."
    )
    return {
        "icon_required": True,
        "icon_dimensions": "128x128",
        "icon_format": "png",
        "icon_status": "pending",
        "icon_prompt": icon_prompt,
        "thumbnail_required": True,
        "thumbnail_dimensions": "1920x960",
        "thumbnail_format": "png",
        "thumbnail_status": "pending",
        "thumbnail_prompt": thumbnail_prompt,
        "support_contact_required": True,
        "support_contact_status": "pending",
        "listing_asset_status": "incomplete",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _build_deterministic(
    prd: dict[str, Any],
    version: str,
    has_ui: bool,
    files: list[str],
) -> dict[str, Any]:
    name = prd.get("plugin_name", "")
    raw_category = str(prd.get("category") or "plugin").lower()
    category = _CATEGORY_MAP.get(raw_category, "Productivity")

    # Keywords: slug words from name + unique nouns from key_features, cap at 10
    name_words = re.findall(r"\b[a-z]{3,}\b", name.lower())
    feature_words = [
        word
        for f in prd.get("features", {}).get("p0", [])
        for word in re.findall(r"\b[a-z]{4,}\b", f.get("name", "").lower())
    ]
    keywords = list(dict.fromkeys(name_words + feature_words))[:10]

    return {
        "plugin_name": name,
        "version": version,
        "category": category,
        "keywords": keywords,
        "target_user": prd.get("target_user", ""),
        "has_ui": has_ui,
        "files": files,
        "support_url": None,
        "author": None,
    }


def _llm_descriptive(
    client: Any,
    prd: dict[str, Any],
    base: dict[str, Any],
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    system = (
        "You are writing copy for a Figma plugin listing. "
        "Return ONLY valid JSON with keys: tagline, short_description, long_description, release_notes.\n"
        "Rules:\n"
        "- tagline: one line, under 100 chars, no punctuation at end\n"
        "- short_description: 2-3 sentences, under 300 chars\n"
        "- long_description: full listing copy, under 1000 chars\n"
        "- release_notes: what this v1 release includes, 1-3 sentences"
    )
    user = (
        f"Plugin name: {base['plugin_name']}\n"
        f"Category: {base['category']}\n"
        f"Target user: {base['target_user']}\n"
        f"Problem: {prd.get('problem', '')}\n"
        f"Key features: {[f.get('name') for f in prd.get('features', {}).get('p0', [])]}\n"
        f"Differentiation: {prd.get('out_of_scope', [])}\n"
        "Write the plugin listing copy."
    )
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
            temperature=0,
            max_tokens=max_tokens,
        )
        data = json.loads(response.choices[0].message.content)
        return {
            "tagline": str(data.get("tagline") or _PLACEHOLDER),
            "short_description": str(data.get("short_description") or _PLACEHOLDER),
            "long_description": str(data.get("long_description") or _PLACEHOLDER),
            "release_notes": str(data.get("release_notes") or _PLACEHOLDER),
        }
    except Exception:
        return {
            "tagline": _PLACEHOLDER,
            "short_description": _PLACEHOLDER,
            "long_description": _PLACEHOLDER,
            "release_notes": _PLACEHOLDER,
        }
