import json
from typing import Any

_UI_KEYWORDS = {
    "panel", "ui", "input", "button", "settings", "search",
    "display", "click", "select", "form", "dialog", "sidebar",
}

_VALID_FILES = {"manifest.json", "code.js", "ui.html"}
# Canonical generation order — manifest first, ui.html always last
_FILE_ORDER = {"manifest.json": 0, "code.js": 1, "ui.html": 2}


def detect_has_ui(prd: dict[str, Any]) -> bool:
    """Deterministically check if plugin needs a UI from PRD feature descriptions."""
    features = prd.get("features", {})
    all_features = features.get("p0", []) + features.get("p1", [])
    text = " ".join(
        f"{f.get('name', '')} {f.get('description', '')}".lower()
        for f in all_features
    )
    return bool(_UI_KEYWORDS & set(text.split()))


def plan_tasks(
    *,
    client: Any,
    prd: dict[str, Any],
    model: str,
    max_tokens: int,
    enable_thinking: bool = False,
) -> list[dict[str, Any]]:
    """
    One LLM call → ordered list of {file, purpose, depends_on}.
    has_ui is determined deterministically before the call.
    Retries once on invalid JSON.
    """
    has_ui = detect_has_ui(prd)
    features = prd.get("features", {})
    p0 = features.get("p0", [])

    system_prompt = (
        "You are a Figma plugin architect. Given a PRD, output ONLY a JSON array of files "
        "to generate, in the order they must be created. Each item has:\n"
        '- "file": filename (manifest.json, code.js, ui.html)\n'
        '- "purpose": one sentence describing what this file does\n'
        '- "depends_on": list of files that must exist before this one\n\n'
        "Rules:\n"
        "- manifest.json is always first, depends_on is always []\n"
        "- code.js is always second\n"
        f"- ui.html: {'include it' if has_ui else 'do NOT include it — this plugin has no UI'}\n"
        "- No files other than the three listed above\n"
        "- No explanation outside the JSON array"
    )
    user_message = (
        f"Plugin name: {prd.get('plugin_name', '')}\n"
        f"Problem: {prd.get('problem', '')}\n"
        f"P0 features: {json.dumps(p0)}\n"
        f"Has UI: {has_ui}\n\n"
        "Output the file task list."
    )

    for attempt in range(2):
        stream = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            temperature=0,
            max_tokens=max_tokens,
            stream=True,
            stream_options={"include_usage": True},
            extra_body={"chat_template_kwargs": {"thinking": enable_thinking}},
        )
        chunks: list[str] = []
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                chunks.append(delta.content)
        raw = "".join(chunks).strip()
        if not raw:
            if attempt == 1:
                raise RuntimeError("task_planner returned empty content after 2 attempts")
            continue
        # Strip markdown fences if present
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            tasks = json.loads(raw)
            if not isinstance(tasks, list):
                raise ValueError("Response is not a JSON array")
            # Validate and filter to known files only
            tasks = [t for t in tasks if t.get("file") in _VALID_FILES]
            # Enforce canonical order regardless of what the model returned
            tasks.sort(key=lambda t: _FILE_ORDER.get(t["file"], 99))
            files = [t["file"] for t in tasks]
            if "manifest.json" not in files or "code.js" not in files:
                raise ValueError("manifest.json or code.js missing from task list")
            return tasks
        except (json.JSONDecodeError, ValueError):
            if attempt == 1:
                raise RuntimeError(f"task_planner returned invalid response after 2 attempts: {raw[:200]}")
            user_message += "\n\nIMPORTANT: Your previous response was not a valid JSON array. Output ONLY a JSON array."
