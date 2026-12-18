# Flow 4: Phase 4 — Code Generation Agent

**Goal:** Dynamically plan and write the actual code files for the Figma plugin based on the PRD, enforcing strict static validation on the outputs.

## Pipeline Steps
1. **Context Loading**
   Loads the *WHAT* from `results/prd.json` and the *HOW* from static coding guidelines in `reference/FIGMA_INSTRUCTIONS.md`.
2. **Task Planning (`agents/task_planner.py`)**
   An LLM call determines the required files dynamically. E.g., it will schedule `manifest.json`, `code.js`, and (if the plugin has a UI) `ui.html`.
3. **Code Generation & Validation Loop (`agents/code_generator.py` & `validators/static_validator.py`)**
   For each planned file:
   - **Generate:** `manifest.json` is built deterministically in code with `"id": "PLUGIN_ID_PLACEHOLDER"` (an internal validator sentinel); `code.js` and `ui.html` are generated via NVIDIA NIM (e.g., `deepseek-v4-flash`).
   - **Validate:** The static validator checks for structural integrity (e.g., `"id": "PLUGIN_ID_PLACEHOLDER"`, required manifest fields, no ES6 imports in `code.js`, valid syntax).
   - **Retry:** If validation fails, the generator is re-prompted once with the specific error context.
4. **Final Output**
   The generated files are saved into `output/<plugin_name>/`. A `TASK_LOG.md` and a structured `logs/phase4_<run_id>.json` are created to track successes and failures.

## End of Pipeline
The files are now ready for Phase 5 (Review), which will inspect any flagged failures or proceed with testing the generated plugin inside Figma.
