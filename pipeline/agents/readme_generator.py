from typing import Any

_PLACEHOLDER_README = """# {name}

> [NEEDS REVIEW] — README generation failed. Please write this manually.

## What it does

## Who it's for

## How to install

1. Open Figma Desktop
2. Create or open a development plugin (`Plugins → Development → New plugin…`) and replace `"PLUGIN_ID_PLACEHOLDER"` in `manifest.json` with your numeric Figma plugin ID
3. Go to `Plugins → Development → Import plugin from manifest…` and select the `manifest.json` file

## Features

## Known limitations
"""


def generate_readme(
    *,
    client: Any,
    prd: dict[str, Any],
    metadata: dict[str, Any],
    model: str,
    max_tokens: int,
) -> str:
    """One LLM call → markdown README string. Falls back to placeholder on failure."""
    name = prd.get("plugin_name", "Plugin")
    p0_features = [f.get("name", "") for f in prd.get("features", {}).get("p0", [])]
    p1_features = [f.get("name", "") for f in prd.get("features", {}).get("p1", [])]
    out_of_scope = [o.get("item", "") for o in (prd.get("out_of_scope") or [])]

    system = (
        "You are writing a README.md for a Figma plugin. "
        "Write clear, developer-friendly markdown. No fluff.\n"
        "Include these sections in order:\n"
        "# [Plugin Name]\n"
        "> tagline\n\n"
        "## What it does\n"
        "## Who it's for\n"
        "## How to install\n"
        "## Features\n"
        "## Known limitations\n\n"
        "For 'How to install', always include:\n"
        "1. Open Figma Desktop\n"
        "2. Create a plugin shell (Plugins → Development → New plugin…) and replace "
        '"PLUGIN_ID_PLACEHOLDER" in manifest.json with the generated numeric plugin ID\n'
        "3. Plugins → Development → Import plugin from manifest… and select manifest.json\n\n"
        "Output only the markdown. No explanation."
    )
    user = (
        f"Plugin name: {name}\n"
        f"Tagline: {metadata.get('tagline', '')}\n"
        f"Problem: {prd.get('problem', '')}\n"
        f"Target user: {prd.get('target_user', '')}\n"
        f"P0 features: {p0_features}\n"
        f"P1 features: {p1_features}\n"
        f"Out of scope (known limitations): {out_of_scope}\n"
        "Write the README now."
    )
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0,
            max_tokens=max_tokens,
        )
        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise ValueError("empty response")
        return content
    except Exception:
        return _PLACEHOLDER_README.format(name=name)
