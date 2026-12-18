import json
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from examples import verify_sample  # noqa: E402
from pipeline.agents.code_generator import _build_manifest  # noqa: E402
from pipeline.validators.static_validator import validate  # noqa: E402

SAMPLE_DIR = REPO_ROOT / "examples" / "sample_plugin"


class SamplePluginContractTests(unittest.TestCase):
    def test_verify_sample_script_passes_offline(self):
        self.assertEqual(verify_sample.main(), 0)

    def test_sample_manifest_ui_and_message_handling_align(self):
        manifest = json.loads((SAMPLE_DIR / "manifest.json").read_text(encoding="utf-8"))
        code_js = (SAMPLE_DIR / "code.js").read_text(encoding="utf-8")
        ui_html = (SAMPLE_DIR / "ui.html").read_text(encoding="utf-8")

        self.assertEqual(manifest["id"], "PLUGIN_ID_PLACEHOLDER")
        self.assertEqual(manifest["api"], "1.0.0")
        self.assertTrue((SAMPLE_DIR / manifest["main"]).is_file())
        self.assertTrue((SAMPLE_DIR / manifest["ui"]).is_file())

        # CSP safety in ui.html: no inline event handlers or external <script src=...>
        self.assertNotRegex(ui_html, r"\son[a-z]+\s*=")
        self.assertNotRegex(ui_html.lower(), r"<script[^>]+src=")

        # Every pluginMessage type posted from ui.html is explicitly handled in code.js
        posted_types = set(
            re.findall(
                r'pluginMessage\s*:\s*\{\s*type\s*:\s*["\']([^"\']+)["\']',
                ui_html,
            )
        )
        self.assertEqual(posted_types, {"create-rectangles", "cancel"})
        for msg_type in posted_types:
            self.assertIn(msg_type, code_js)
        self.assertIn("figma.ui.onmessage", code_js)
        self.assertIn("figma.closePlugin()", code_js)

    def test_sample_files_pass_all_validator_layers_without_warnings(self):
        for filename in ("manifest.json", "code.js", "ui.html"):
            content = (SAMPLE_DIR / filename).read_text(encoding="utf-8")
            passed, violations, layers = validate(filename, content, has_ui=True)
            self.assertTrue(passed, f"{filename} failed: {violations}")
            self.assertEqual(violations, [])
            self.assertNotIn("warnings", layers)


class StaticValidatorUnitTests(unittest.TestCase):
    def test_manifest_validation_enforces_required_fields_and_placeholder_id(self):
        bad_json_ok, bad_json_errs, _ = validate("manifest.json", "{bad", has_ui=False)
        self.assertFalse(bad_json_ok)
        self.assertTrue(any("Invalid JSON" in err for err in bad_json_errs))

        wrong_id = json.dumps(
            {
                "name": "Test",
                "id": "1234567890",
                "api": "1.0.0",
                "main": "code.js",
                "editorType": ["figma"],
            }
        )
        ok, errs, _ = validate("manifest.json", wrong_id, has_ui=True)
        self.assertFalse(ok)
        self.assertIn("id must be PLUGIN_ID_PLACEHOLDER", errs)
        self.assertTrue(any('manifest missing "ui"' in err for err in errs))

    def test_deterministic_manifest_builder_uses_placeholder_id(self):
        raw_with_ui, tokens = _build_manifest({"plugin_name": "Demo"}, has_ui=True)
        parsed = json.loads(raw_with_ui)
        self.assertEqual(tokens, {"input": 0, "output": 0})
        self.assertEqual(parsed["id"], "PLUGIN_ID_PLACEHOLDER")
        self.assertEqual(parsed["ui"], "ui.html")
        passed, errs, _ = validate("manifest.json", raw_with_ui, has_ui=True)
        self.assertTrue(passed, errs)

        raw_no_ui, _ = _build_manifest({"plugin_name": "Headless"}, has_ui=False)
        self.assertNotIn("ui", json.loads(raw_no_ui))

    def test_code_js_syntax_and_sandbox_pattern_checks(self):
        valid_js = (
            "figma.showUI(__html__, { width: 240, height: 120 });\n"
            "figma.ui.onmessage = function (msg) {\n"
            "  if (msg && msg.type === 'cancel') { figma.closePlugin(); }\n"
            "};\n"
            "console.log('ready');\n"
        )
        passed, errs, layers = validate("code.js", valid_js, has_ui=True)
        self.assertTrue(passed, errs)
        self.assertEqual(layers["syntax"], "pass")
        self.assertIn("warnings", layers)

        bad_js = "import x from 'y';\ndocument.body.innerHTML = '';\nlocalStorage.getItem('k');\n// TODO\n"
        bad_ok, bad_errs, bad_layers = validate("code.js", bad_js, has_ui=False)
        self.assertFalse(bad_ok)
        self.assertNotEqual(bad_layers["syntax"], "pass")
        self.assertTrue(any("document." in err for err in bad_errs))
        self.assertTrue(any("localStorage" in err for err in bad_errs))

    def test_ui_html_structural_validation(self):
        ok, errs, _ = validate("ui.html", "<div>hello</div>", has_ui=True)
        self.assertFalse(ok)
        self.assertIn("No <script> tag found", errs)
        self.assertIn("No message handler found", errs)


if __name__ == "__main__":
    unittest.main()
