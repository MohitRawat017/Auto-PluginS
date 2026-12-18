# Flow 5: Phase 5 — Packaging & Release Preparation

**Goal:** Verify generated plugin assets, generate store metadata, build user documentation, and package the final plugin into a release-ready ZIP file for publishing.

## Pipeline Steps

1. **Phase 4 Outcome Verification**
   - The runner loads the latest log file from `logs/phase4_*.json`.
   - It verifies that the status is `"success"` and no files failed static validation.

2. **File Completeness Audit**
   - Audits the output folder (`output/<plugin_slug>/`) to ensure all planned files are present:
     - `manifest.json`
     - `code.js`
     - `ui.html` (if the plugin requires a UI)

3. **Metadata Generation (`agents/metadata_generator.py`)**
   - Calls an LLM (configured as `metadata_model` in `config.yaml`) to write the Figma Community listing metadata.
   - Generates tagline, search tags, category tags, and descriptive copy.
   - Outputs this to `pipeline_meta/<slug>_<timestamp>/plugin_metadata.json`.

4. **Community Assets Mapping**
   - Maps out the layout, dimensions, and specifications for community assets (like icons, promotional covers, and screenshots) based on Figma's marketplace guidelines.
   - Outputs this spec to `pipeline_meta/<slug>_<timestamp>/community_assets.json`.

5. **User Documentation Generation (`agents/readme_generator.py`)**
   - Uses an LLM (`readme_model`) to draft a professional, user-facing `README.md` for the plugin.
   - Details installation instructions, feature listings, troubleshooting, and API usage.
   - Saves it directly in the plugin output directory: `output/<plugin_slug>/README.md`.

6. **Release Manifest Creation (`agents/package_builder.py`)**
   - Generates a `release_manifest.json` inside the plugin folder containing versioning details (`v0.1.0`), file checksums/sizes, and metadata tags.

7. **ZIP Packaging**
   - Packages the distribution files (`manifest.json`, `code.js`, `ui.html`, `README.md`) into a single compressed archive.
   - Saves the archive to `output/<plugin_slug>_v<version>.zip`.

8. **Release Summary**
   - Compiles a final release log confirming compilation details, package file sizes, and verification status.

---

## Output Directories & Artifacts

After running Phase 5, the following files are produced:

```text
output/
  └── <plugin_slug>/
      ├── manifest.json
      ├── code.js
      ├── ui.html (optional)
      └── README.md
  └── <plugin_slug>_v<version>.zip  <-- Release archive (replace PLUGIN_ID_PLACEHOLDER in manifest.json with a Figma ID before import/publishing)

pipeline_meta/
  └── <plugin_slug>_<timestamp>/
      ├── plugin_metadata.json      <-- Listing tagline, tags, and description
      ├── community_assets.json     <-- Dimensions & specifications for images
      └── release_summary.json      <-- Build verification log
```
