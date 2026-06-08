import json
import re
from typing import Any


# Blocking violations — these will prevent the plugin from working
_BLOCKING_PATTERNS_ALL = [
    (r"(?m)^import\s", "ES module import detected — not supported in Figma sandbox"),
    (r"(?m)^export\s", "ES module export detected — not supported in Figma sandbox"),
    ("TODO", "Unimplemented TODO found in output"),
]

_BLOCKING_PATTERNS_JS_ONLY = [
    ("localStorage", "localStorage not available in Figma sandbox"),
    ("document.", "DOM API document. detected — not available in code.js (use ui.html)"),
]

# Warnings only — logged but do not fail validation
_WARNING_PATTERNS_JS_ONLY = [
    ("console.log", "console.log found (non-blocking) — consider figma.notify() for user feedback"),
]


def validate(filename: str, content: str, *, has_ui: bool = False) -> tuple[bool, list[str], dict[str, Any]]:
    """
    Run structural, syntax, and pattern checks on generated file content.
    Returns (passed, violations, layer_results).
    Warnings are included in layer_results but do not cause passed=False.
    """
    violations: list[str] = []
    warnings: list[str] = []
    layers: dict[str, Any] = {"structural": "pass", "syntax": "n/a", "pattern": "pass"}

    # Layer 1 — Structural
    structural_errors = _structural_check(filename, content, has_ui=has_ui)
    if structural_errors:
        violations.extend(structural_errors)
        layers["structural"] = f"fail: {'; '.join(structural_errors)}"

    # Layer 2 — Syntax (JS only)
    if filename.endswith(".js"):
        syntax_result = _syntax_check(content)
        layers["syntax"] = syntax_result
        if syntax_result != "pass":
            violations.append(syntax_result)

    # Layer 3 — Pattern (JS and HTML)
    if filename.endswith(".js") or filename.endswith(".html"):
        errors, file_warnings = _pattern_check(content, js_only=filename.endswith(".js"))
        if errors:
            violations.extend(errors)
            layers["pattern"] = f"fail: {'; '.join(errors)}"
        if file_warnings:
            warnings.extend(file_warnings)
            layers["warnings"] = file_warnings

    return len(violations) == 0, violations, layers


def _structural_check(filename: str, content: str, *, has_ui: bool = False) -> list[str]:
    errors: list[str] = []
    if filename == "manifest.json":
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            return [f"Invalid JSON: {exc}"]
        for field in ("name", "id", "api", "main", "editorType"):
            if field not in parsed:
                errors.append(f"Missing required field: {field}")
        if parsed.get("id") != "PLUGIN_ID_PLACEHOLDER":
            errors.append("id must be PLUGIN_ID_PLACEHOLDER")
        if parsed.get("api") != "1.0.0":
            errors.append("api must be 1.0.0")
        if not isinstance(parsed.get("editorType"), list):
            errors.append("editorType must be an array")
        if has_ui and "ui" not in parsed:
            errors.append('manifest missing "ui": "ui.html" field — plugin has a UI')
    elif filename == "code.js":
        if len(content.strip()) < 100:
            errors.append("code.js suspiciously short")
        if "figma." not in content:
            errors.append("No Figma API calls found")
    elif filename == "ui.html":
        lower = content.lower()
        if "<script>" not in lower:
            errors.append("No <script> tag found")
        if "window.onmessage" not in content and "addeventlistener" not in lower:
            errors.append("No message handler found")
    return errors


def _syntax_check(content: str) -> str:
    try:
        import esprima
        esprima.parseScript(content)
        return "pass"
    except Exception as exc:
        return f"fail: {exc}"


def _pattern_check(content: str, js_only: bool = False) -> tuple[list[str], list[str]]:
    def matches(pattern: str) -> bool:
        return bool(re.search(pattern, content))

    errors = [msg for pattern, msg in _BLOCKING_PATTERNS_ALL if matches(pattern)]
    warnings: list[str] = []

    if js_only:
        errors += [msg for pattern, msg in _BLOCKING_PATTERNS_JS_ONLY if pattern in content]
        warnings += [msg for pattern, msg in _WARNING_PATTERNS_JS_ONLY if matches(pattern)]

    return errors, warnings
