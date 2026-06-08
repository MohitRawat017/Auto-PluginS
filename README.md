# PluAgent: End-to-End Autonomous Figma Plugin Generator

PluAgent is a multi-agent AI pipeline designed to automate the entire lifecycle of Figma plugin creation: from market research and idea selection to product specification, code generation with static verification, and release packaging.

The system is split into **5 sequential phases**, where each phase's output is structured as JSON/Markdown to feed directly into the next stage.

---

## 🛠️ Architecture & Pipeline Flow

```text
       [ FIGMA MARKETPLACE ]
                 │
                 ▼
┌────────────────────────────────┐
│   Phase 1: Discovery Scraper   │ ──► Run: python -m pipeline.phase1.run
└────────────────────────────────┘     Output: results/output.json
                 │
                 ▼
┌────────────────────────────────┐
│   Phase 2: Idea Selection      │ ──► Run: python -m pipeline.phase2.run
└────────────────────────────────┘     Output: results/selected_idea.json
                 │
                 ▼
┌────────────────────────────────┐
│   Phase 3: PRD Generator       │ ──► Run: python -m pipeline.phase3.run
└────────────────────────────────┘     Output: results/prd.json & results/prd.md
                 │
                 ▼
┌────────────────────────────────┐
│   Phase 4: Code Generator      │ ──► Run: python -m pipeline.phase4.run
└────────────────────────────────┘     Output: output/<plugin_slug>/ (code.js, ui.html)
                 │
                 ▼
┌────────────────────────────────┐
│   Phase 5: Release Packaging   │ ──► Run: python -m pipeline.phase5.run
└────────────────────────────────┘     Output: output/<plugin_slug>_v<version>.zip & pipeline_meta/
```

---

## 🚀 Execution & Command Reference

### Setup
Ensure you have your environment variables set up in a `.env` file at the root:
```env
GROQ_API_KEY=your_groq_key
NVIDIA_API_KEY=your_nvidia_key
# Add other API keys as configured in config.yaml
```

Run package installation:
```bash
pip install -r requirements.txt
# Or if using uv:
uv pip install -r requirements.txt
```

---

### Phase 1: Research & Discovery Scraper
*   **Command**: `python -m pipeline.phase1.run`
*   **What it does**: Scrapes the Figma plugin store (via Apify) to find trending plugins, checks Google Trends, and scores them for complexity and opportunity score.
*   **Primary Output**: `results/output.json`

### Phase 2: Idea Filter & Selection
*   **Command**: `python -m pipeline.phase2.run`
*   **What it does**: Applies hard filters (e.g., install limits, keywords) to the scrapped list, enriches candidates with Google search query reports to identify user pain points, scores them, and selects a single best plugin concept.
*   **Primary Output**: `results/selected_idea.json`

### Phase 3: Product Requirements Document (PRD)
*   **Command**: `python -m pipeline.phase3.run`
*   **What it does**: Takes the selected idea and compiles a detailed PRD mapping out target user personas, UI requirements, feature workflows, and Figma API calls.
*   **Primary Output**: `results/prd.json` and `results/prd.md`

### Phase 4: Code Generation & Static Validator Loop
*   **Command**: `python -m pipeline.phase4.run`
*   **What it does**: Reads the PRD, plans required files (`manifest.json`, `code.js`, `ui.html`), triggers the generation LLM, and runs them through a 3-layer in-memory parser (using `esprima2` to check JavaScript syntax and sandbox rule violations). If a rule is violated, it retries with error logs.
*   **Primary Output**: `output/<plugin_slug>/code.js`, `manifest.json`, and `ui.html`.

### Phase 5: Packaging & Release Preparation
*   **Command**: `python -m pipeline.phase5.run`
*   **What it does**: 
    1. Audits code generation logs and validates that required outputs are complete.
    2. Uses LLMs to generate promotional Figma Community tags, a tagline, and description copy.
    3. Generates user documentation (`README.md`) inside the plugin folder.
    4. Bundles the final source files into a distribution-ready zip file.
*   **Primary Output**: 
    *   `output/<plugin_slug>_v<version>.zip` (Figma upload package)
    *   `pipeline_meta/<plugin_slug>_<timestamp>/` (Figma store listing metadata & community assets specification)

---

## ⚙️ Configuration (`config.yaml`)

You can fully customize the behavior of the agents, thresholds, and model endpoints in `config.yaml`:
*   **LLM Models**: Map different agents to different LLMs (e.g., `deepseek-v4-flash` via Nvidia NIM for codegen, `groq/compound-mini` for fast selection enrichment).
*   **Scoring Weights**: Adjust weights for opportunity calculation (`installs`, `likes`, `trend_score`).
*   **Static Validation Rules**: Change warning thresholds, strict criteria, and timeouts.
