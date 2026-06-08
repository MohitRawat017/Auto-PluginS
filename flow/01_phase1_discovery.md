# Flow 1: Phase 1 — Foundation & Research Pipeline

**Goal:** Discover viable Figma plugin opportunities by scraping existing data, measuring demand, and filtering out overly complex ideas.

## Pipeline Steps
1. **Apify Scraper (`scrapers/apify_scraper.py`)**
   Pulls raw plugin data (installs, likes, category, etc.) from the Figma community using an Apify actor.
2. **Google Trends Enrichment (`trends/google_trends.py`)**
   Enriches each plugin's core keyword with momentum metrics via Google Trends to measure rising/falling demand.
3. **Score Computation (`agents/scorer.py` & basic math)**
   Calculates a deterministic demand score based on normalized installs, likes, and trend scores.
4. **Groq LLM Scoring (`agents/scorer.py`)**
   Uses an LLM (e.g., `openai/gpt-oss-20b`) to assess the complexity (1-10) and generate an "opportunity note". Plugins exceeding the complexity threshold are filtered out.
5. **Persistence (`db/database.py`)**
   Saves all raw, scored, and filtered data into a local SQLite database (`db/pipeline.db`).
6. **Reporting (`utils/report.py`)**
   Outputs `results/output.json` containing the top N ideas and a human-readable `results/report.md`.

## Data Handoff
Phase 1 outputs `results/output.json`, which acts as the direct input for Phase 2.
