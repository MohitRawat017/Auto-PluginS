import json
import re
from typing import Any


def generate_file(
    *,
    client: Any,
    filename: str,
    prd: dict[str, Any],
    instructions: str,
    task: dict[str, Any],
    context: dict[str, str],
    model: str,
    max_tokens: int,
    retry_errors: list[str] | None = None,
    enable_thinking: bool = False,
    has_ui: bool = False,
) -> tuple[str, dict[str, int]]:
    """
    One LLM call using streaming. Returns (raw file content, token counts).
    Streaming avoids silent blocking on slow free-tier endpoints.
    Pass retry_errors on a retry attempt to include validation context.
    """
    # manifest.json is fully deterministic from PRD data — skip the LLM entirely.
    # The model consistently hallucinates IDs or drops the "ui" field; build it in code.
    if filename == "manifest.json":
        return _build_manifest(prd, has_ui=has_ui)

    system_prompt = (
        "You are a Figma plugin developer. Write production-quality JavaScript for Figma plugins.\n\n"
        "Follow these instructions exactly:\n"
        f"{instructions}\n\n"
        "Output ONLY the raw file content. No markdown fences, no explanation."
    )
    user_message = _build_user_message(filename, prd, task, context, has_ui=has_ui)

    if retry_errors:
        error_list = "\n".join(f"- {e}" for e in retry_errors)
        user_message += (
            f"\n\nIMPORTANT: Your previous attempt failed validation with these errors:\n"
            f"{error_list}\n\n"
            "Fix these issues in your new output. Output only the corrected file content."
        )

    stream = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        temperature=0.2,
        max_tokens=max_tokens,
        stream=True,
        stream_options={"include_usage": True},
        extra_body={"chat_template_kwargs": {"thinking": enable_thinking}},
    )

    chunks: list[str] = []
    usage = None
    for chunk in stream:
        # Final chunk carries usage when stream_options include_usage=True
        if hasattr(chunk, "usage") and chunk.usage is not None:
            usage = chunk.usage
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta.content:
            chunks.append(delta.content)

    content = "".join(chunks)
    if not content.strip():
        raise RuntimeError(
            f"Model returned empty content for {filename}. "
            "Check max_output_tokens or try again — free-tier endpoints may drop responses under load."
        )
    tokens = {
        "input": getattr(usage, "prompt_tokens", 0) if usage else 0,
        "output": getattr(usage, "completion_tokens", 0) if usage else 0,
    }
    return _strip_fences(content), tokens


def _build_user_message(
    filename: str,
    prd: dict[str, Any],
    task: dict[str, Any],
    context: dict[str, str],
    has_ui: bool = False,
) -> str:
    name = prd.get("plugin_name", "")
    features = prd.get("features", {})
    p0 = features.get("p0", [])
    has_ui = "ui.html" in {t for t in context} or any(
        t.get("file") == "ui.html" for t in [task]
    )

    if filename == "manifest.json":
        plugin_has_ui = has_ui or bool(context.get("ui.html"))
        ui_field_instruction = (
            'Include \"ui\": \"ui.html\" in the JSON because this plugin has a UI panel.'
            if plugin_has_ui else
            'Do NOT include a \"ui\" field — this plugin has no UI.'
        )
        return (
            f"Generate manifest.json for this plugin.\n\n"
            f"Plugin name: {name}\n"
            f"Has UI: {plugin_has_ui}\n"
            f"P0 features: {json.dumps(p0)}\n"
            f"{ui_field_instruction}\n\n"
            "Output only valid JSON."
        )
    if filename == "code.js":
        return (
            f"Generate code.js for this plugin.\n\n"
            f"Plugin name: {name}\n"
            f"Problem it solves: {prd.get('problem', '')}\n"
            f"Target user: {prd.get('target_user', '')}\n"
            f"P0 features to implement: {json.dumps(p0)}\n"
            f"Acceptance criteria: {json.dumps(prd.get('acceptance_criteria', []))}\n"
            f"Figma API methods to use: {json.dumps(prd.get('figma_api_surface', []))}\n"
            f"Has UI: {has_ui or bool(context.get('ui.html'))}\n"
            f"Build notes: {json.dumps(prd.get('build_notes', []))}\n\n"
            "IMPORTANT: When building scan results to send to ui.html, each result object "
            "must include a `nodeId` property set to the node's `.id` value. "
            "The UI uses `item.nodeId` to select layers on click.\n\n"
            "REQUIRED: The very first line of code.js MUST be a comment listing every "
            "message type string that code.js listens for from ui.html. Use this exact format:\n"
            "// MESSAGE_TYPES: TYPE_ONE, TYPE_TWO, TYPE_THREE\n"
            "Every string in figma.ui.onmessage that checks msg.type must appear in this list. "
            "The ui.html generator will read this line to know exactly what to send.\n\n"
            "Output only the JavaScript. No markdown, no fences."
        )
    if filename == "ui.html":
        code_js = context.get("code.js", "")
        msg_types = _extract_message_types(code_js)
        return (
            f"Generate ui.html for this plugin.\n\n"
            f"Plugin name: {name}\n"
            f"Features the UI must support: {json.dumps(p0)}\n"
            f"Message types that code.js listens for (use these EXACT strings in postMessage calls):\n"
            f"{json.dumps(msg_types)}\n\n"
            "CRITICAL: Every button or action in the UI that triggers plugin logic MUST send "
            "a postMessage with a type string from the list above. Do not invent new type names.\n\n"
            "Output only the HTML file content. No markdown, no fences."
        )
    raise ValueError(f"Unknown filename: {filename}")


def _extract_message_types(code_js: str) -> list[str]:
    """
    Parse the required // MESSAGE_TYPES: comment from the first line of code.js.
    Falls back to regex scan if the comment is absent (e.g. on a retry with old code).
    """
    first_line = code_js.split("\n", 1)[0] if code_js else ""
    match = re.match(r"//\s*MESSAGE_TYPES:\s*(.+)", first_line)
    if match:
        return [t.strip() for t in match.group(1).split(",") if t.strip()]
    # Fallback: scan for msg.type === 'TYPE' patterns in onmessage handler
    return list(dict.fromkeys(
        re.findall(r'msg\.type\s*===?\s*["\']([A-Z_]+)["\']', code_js)
    ))


def _build_manifest(prd: dict[str, Any], has_ui: bool) -> tuple[str, dict[str, int]]:
    """Build manifest.json deterministically from PRD data. No LLM call needed."""
    manifest: dict[str, Any] = {
        "name": prd.get("plugin_name", "Plugin"),
        "id": "PLUGIN_ID_PLACEHOLDER",
        "api": "1.0.0",
        "main": "code.js",
        "editorType": ["figma"],
    }
    if has_ui:
        manifest["ui"] = "ui.html"
    return json.dumps(manifest, indent=2), {"input": 0, "output": 0}


def _strip_fences(content: str) -> str:
    """Remove markdown code fences if the model wrapped the output."""
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```[^\n]*\n?", "", content)
        content = re.sub(r"\n?```$", "", content.strip())
    return content.strip()
