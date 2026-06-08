# PluAgent: End-to-End Flow Overview

PluAgent is an automated AI pipeline designed to discover, select, spec out, and build Figma plugins end-to-end. The system operates in a sequential, 5-phase pipeline where the output of one phase serves as the direct input to the next.

## The 5 Phases

1. **Phase 1: Foundation & Research Pipeline (Discovery)**
   Scrapes the Figma plugin marketplace, enriches data with Google Trends, and scores plugins for complexity and opportunity to identify market gaps.
2. **Phase 2: Idea Selection Agent**
   Applies hard filters to the Phase 1 output, uses web search to enrich ideas with real user pain points, scores the ideas, and selects the single best opportunity for development.
3. **Phase 3: PRD Generation**
   Takes the selected idea and generates a comprehensive Product Requirements Document (PRD) detailing features, target users, and required Figma APIs.
4. **Phase 4: Code Generation Agent**
   Reads the PRD and static Figma coding instructions to dynamically plan tasks and generate the actual `manifest.json`, `code.js`, and `ui.html` for the plugin using LLMs.
5. **Phase 5: Release Preparation & Packaging**
   Audits generated files, uses LLMs to generate promotional listing metadata and user documentation (`README.md`), and packages the build into a release-ready ZIP distribution.

## Directory Structure Flow

```text
results/output.json (From Phase 1)
       ↓
results/selected_idea.json (From Phase 2)
       ↓
results/prd.json & results/prd.md (From Phase 3)
       ↓
output/<plugin_name>/manifest.json, code.js, ui.html (From Phase 4)
       ↓
output/<plugin_name>_v<version>.zip & pipeline_meta/ (From Phase 5)
```

Each subsequent flow document breaks down these phases in detail.

