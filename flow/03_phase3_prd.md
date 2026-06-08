# Flow 3: Phase 3 — PRD Generation

**Goal:** Translate the selected plugin idea into a clear, unambiguous Product Requirements Document (PRD) detailing exactly *what* to build.

## Pipeline Steps
1. **API Matching (`reference/figma_api_reference.yaml`)**
   Reads a static YAML file containing Figma API patterns. It deterministically matches the features of the selected idea against this file to deduce which Figma APIs will be necessary.
2. **PRD Generation (`agents/prd_generator.py`)**
   A single rich LLM call (e.g., `gpt-oss-120b`) takes the selected idea brief and the matched APIs to write a structured PRD.
   The PRD includes:
   - Target User & Problem Statement
   - Feature List with Priorities (P0, P1, P2)
   - Testable Acceptance Criteria
   - Figma API Surface
   - Out of Scope features
3. **Output Writing**
   Saves the human-readable document to `results/prd.md` and the machine-readable version to `results/prd.json`.

## Data Handoff
Phase 3 outputs `results/prd.json`. Phase 4 will use this JSON, along with static coding instructions (`reference/FIGMA_INSTRUCTIONS.md`), to generate the plugin code.
