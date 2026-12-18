"""Validate the hand-written sample plugin with PluAgent's static validator.

Usage (from the repository root, with requirements installed):

    python examples/verify_sample.py

No API keys are needed. Exit code 0 means all three files passed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.validators.static_validator import validate  # noqa: E402

SAMPLE_DIR = Path(__file__).resolve().parent / "sample_plugin"
FILES = ("manifest.json", "code.js", "ui.html")


def main() -> int:
    contents = {name: (SAMPLE_DIR / name).read_text(encoding="utf-8") for name in FILES}
    manifest = json.loads(contents["manifest.json"])
    has_ui = "ui" in manifest

    failed = False
    for name in FILES:
        passed, violations, layers = validate(name, contents[name], has_ui=has_ui)
        print(f"{name}: {'PASS' if passed else 'FAIL'} {layers}")
        for violation in violations:
            print(f"  - {violation}")
        failed = failed or not passed
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
