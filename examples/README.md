# Offline example

This folder lets you inspect the PluAgent plugin output format without any API keys.

- `sample_plugin/` is a **hand-written reference fixture** (explicitly distinct from LLM-generated pipeline output under `output/`) that follows the same file contract Phase 4 produces:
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

`PLUGIN_ID_PLACEHOLDER` is an internal sentinel required by `verify_sample.py` and `static_validator.py`, not a valid Figma plugin ID. Replace it before importing into Figma:

1. Open Figma Desktop and create a new plugin shell (**Plugins → Development → New plugin…**) to get a numeric plugin ID.
2. Replace `"PLUGIN_ID_PLACEHOLDER"` in `examples/sample_plugin/manifest.json` with that numeric ID (run `verify_sample.py` before changing the ID, and keep `"PLUGIN_ID_PLACEHOLDER"` in git).
3. Go to **Plugins → Development → Import plugin from manifest…** and select `examples/sample_plugin/manifest.json`.
4. Run **Sample Rectangle Creator** from **Plugins → Development**. Choose a count (1–20), click **Create rectangles**, and the plugin creates, selects, and zooms to the rectangles. **Cancel** closes the plugin.
