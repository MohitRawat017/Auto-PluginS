# Offline example

This folder lets you inspect the PluAgent plugin output format without any API keys.

- `sample_plugin/` is a small, **hand-written** Figma plugin (not LLM-generated) that follows the same file contract Phase 4 produces:
  - `manifest.json` — `id: "PLUGIN_ID_PLACEHOLDER"`, `api: "1.0.0"`, `main: "code.js"`, `ui: "ui.html"`, `editorType: ["figma"]`
  - `code.js` — creates N rectangles (1–20) on the current page, selects them, zooms to them, and notifies the user
  - `ui.html` — count input with Create and Cancel buttons
- `verify_sample.py` runs `pipeline.validators.static_validator.validate()` on all three files and exits non-zero if any file fails.

## Validate

From the repository root:

```bash
pip install -r requirements.txt
python examples/verify_sample.py
```

Expected output:

```text
manifest.json: PASS
code.js: PASS
ui.html: PASS
```

## Load in Figma Desktop

1. Open Figma Desktop.
2. Go to **Plugins → Development → Import plugin from manifest…**
3. Select `examples/sample_plugin/manifest.json`.
4. If Figma rejects the placeholder ID, create a new plugin (**Plugins → Development → New plugin…**) and copy its numeric ID into `manifest.json`, then import again.
5. Run **Sample Rectangle Creator** from **Plugins → Development**. Choose a count (1–20), click **Create rectangles**, and the plugin creates, selects, and zooms to the rectangles. **Cancel** closes the plugin.
