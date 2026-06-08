# Flow 2: Phase 2 — Idea Selection Agent

**Goal:** Take the ranked list of ideas from Phase 1, filter them rigidly, enrich them with web context, and autonomously pick the single best idea.

## Pipeline Steps
1. **Hard Filtering (`filters/hard_filters.py`)**
   Applies deterministic, zero-cost rules to reject ideas that are market leaders (>500k installs), too complex, inactive, or saturated. If 0 ideas survive, it triggers a Phase 1 retry with different parameters (e.g., sorting by recent).
2. **Web Enrichment (`enrichment/web_enricher.py`)**
   Uses `groq/compound-mini` to perform real web searches for user complaints, missing features, and competitor weaknesses regarding the surviving ideas.
3. **Scoring Agent (`agents/selector.py`)**
   Uses an LLM to score each enriched idea across four dimensions (Gap clarity, Differentiation potential, Monetization fit, Build confidence) resulting in a weighted score.
4. **Selection & Briefing**
   The LLM evaluates all scores and selects the winning idea. It then generates a rich pre-PRD brief populating target users, problem statements, and key features.
   
## Data Handoff
Phase 2 outputs `results/selected_idea.json`. This enriched JSON contract is the sole input for Phase 3.
