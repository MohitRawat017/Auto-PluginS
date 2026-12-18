# PluAgent — Autonomous Figma Plugin Generator

> Repository: `Auto-PluginS` · Python package: `pluagent`

PluAgent is a five-phase AI pipeline that takes a Figma plugin from market research to a release-ready ZIP: discover opportunities on the Figma Community marketplace, select one idea, write a product requirements document (PRD), generate and statically validate plugin code, then package it with listing metadata and documentation.

Each phase reads the previous phase's output file, so you can inspect or rerun stages independently.

**No API keys?** Inspect the hand-written example plugin in [`examples/sample_plugin/`](examples/sample_plugin/) and validate it offline with `python examples/verify_sample.py` (see [Offline example](#offline-example-no-api-keys)).

---

## Contents

- [Pipeline overview](#pipeline-overview)
- [Architecture](#architecture)
- [Phase details and credentials](#phase-details-and-credentials)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Running the pipeline](#running-the-pipeline)
- [Offline example (no API keys)](#offline-example-no-api-keys)
- [Installing and using a generated plugin](#installing-and-using-a-generated-plugin)
- [Testing and checks](#testing-and-checks)
- [Limitations](#limitations)
- [License](#license)

---

## Pipeline overview

| Phase | Command | Input | Primary output | API credentials |
|---|---|---|---|---|
| 1. Discovery | `python -m pipeline.phase1.run` | `config.yaml` | `results/output.json` (top ideas) + `results/report.md` | `APIFY_API_TOKEN`, `GROQ_API_KEY` |
| 2. Selection | `python -m pipeline.phase2.run` | `results/output.json` | `results/selected_idea.json` | `GROQ_API_KEY` |
| 3. PRD | `python -m pipeline.phase3.run` | `results/selected_idea.json` | `results/prd.json`, `results/prd.md` | `GROQ_API_KEY` |
| 4. Code generation | `python -m pipeline.phase4.run` | `results/prd.json` + `reference/FIGMA_INSTRUCTIONS.md` | `output/<plugin_slug>/` (`manifest.json`, `code.js`, `ui.html` when the PRD needs a UI, `TASK_LOG.md`) and `logs/phase4_<run_id>.json` | `NVIDIA_API_KEY` |
| 5. Packaging | `python -m pipeline.phase5.run` | latest `logs/phase4_*.json` + `results/prd.json` | `output/<plugin_slug>_v<version>.zip`, `output/<plugin_slug>/README.md`, `output/<plugin_slug>/release_manifest.json`, `pipeline_meta/<slug>_<timestamp>/` | `GROQ_API_KEY` |

Run commands from the repository root: all paths (`config.yaml`, `results/`, `output/`, `logs/`, `pipeline_meta/`, `data/pipeline.db`) are relative to the working directory. `results/`, `output/`, `logs/`, and `pipeline_meta/` are git-ignored and created during a run.

---

## Architecture

```mermaid
flowchart TD
    CFG["config.yaml"] --> P1
    APIFY["Apify Figma scraper<br/>APIFY_API_TOKEN"] --> P1
    TRENDS["Google Trends<br/>(pytrends, no key)"] --> P1

    subgraph P1["Phase 1 — Discovery"]
        A1["Scrape plugin marketplace,<br/>score complexity and opportunity"] --> DB[("data/pipeline.db<br/>plugin_ideas cache")]
        A1 --> O1["results/output.json<br/>results/report.md"]
    end

    GROQ["Groq API<br/>GROQ_API_KEY"] -.-> P1
    O1 --> P2

    subgraph P2["Phase 2 — Selection"]
        A2["Hard filters, web enrichment,<br/>LLM scoring, pick best idea"] --> O2["results/selected_idea.json"]
    end
    GROQ -.-> P2

    O2 --> P3
    subgraph P3["Phase 3 — PRD"]
        A3["Generate PRD + match Figma APIs"] --> O3["results/prd.json<br/>results/prd.md"]
    end
    GROQ -.-> P3

    O3 --> P4
    REF["reference/FIGMA_INSTRUCTIONS.md<br/>figma_api_reference.yaml"] --> P4
    NVIDIA["NVIDIA NIM endpoint<br/>NVIDIA_API_KEY"] -.-> P4
    subgraph P4["Phase 4 — Code generation"]
        A4["Plan files, generate manifest/code/ui,<br/>validate (structural + esprima + patterns),<br/>retry failed files"] --> O4["output/&lt;slug&gt;/<br/>logs/phase4_&lt;run_id&gt;.json"]
    end

    O4 --> P5
    subgraph P5["Phase 5 — Packaging"]
        A5["Audit outputs, generate metadata + README,<br/>build release manifest and ZIP"] --> O5["output/&lt;slug&gt;_v&lt;version&gt;.zip<br/>pipeline_meta/&lt;slug&gt;_&lt;timestamp&gt;/"]
    end
    GROQ -.-> P5
```

---

## Phase details and credentials

### Phase 1 — Discovery (`pipeline/phase1/run.py`)

- **Requires:** `APIFY_API_TOKEN` and `GROQ_API_KEY` (raises `RuntimeError` if either is missing).
- Scrapes the Figma marketplace with the Apify actor configured in `config.yaml` (`crawlerbros/figma-community-scraper` by default), enriches plugins with Google Trends scores (pytrends, no key), and asks a Groq-hosted LLM (`scoring.llm_model`, default `openai/gpt-oss-20b`) to estimate complexity.
- Filters and scores opportunities with the weights and thresholds in `config.yaml`, stores rows in `data/pipeline.db`, and writes `results/output.json` plus a Markdown report.

### Phase 2 — Idea selection (`pipeline/phase2/run.py`)

- **Requires:** `GROQ_API_KEY`.
- Reads `results/output.json`, applies hard filters, enriches the top candidates with web-search context (LLM tool use via Groq), scores them with the configured Groq model, and selects the single best idea.
- Writes `results/selected_idea.json`.

### Phase 3 — PRD generation (`pipeline/phase3/run.py`)

- **Requires:** `GROQ_API_KEY`.
- Reads `results/selected_idea.json`, matches relevant Figma APIs from `reference/figma_api_reference.yaml`, and generates the product requirements document with a Groq-hosted model (`phase3.model`, default `openai/gpt-oss-120b`).
- Writes `results/prd.json` and `results/prd.md`.

### Phase 4 — Code generation and static validation (`pipeline/phase4/run.py`)

- **Requires:** `NVIDIA_API_KEY`.
- Reads `results/prd.json` and `reference/FIGMA_INSTRUCTIONS.md`, plans the files to generate (`manifest.json`, `code.js`, `ui.html` when needed), and calls the OpenAI-compatible NVIDIA NIM endpoint configured in `config.yaml` (`deepseek-ai/deepseek-v4-flash` by default).
- Every generated file passes through `pipeline/validators/static_validator.py`:
  1. **Structural checks** — required manifest fields, `id == "PLUGIN_ID_PLACEHOLDER"`, `api == "1.0.0"`, `editorType` array, `ui` entry when a UI exists; `code.js` contains `figma.` calls and is not trivially short; `ui.html` contains a `<script>` tag and a message handler.
  2. **Syntax check** — `code.js` is parsed with `esprima2`.
  3. **Pattern checks** — blocks `import`/`export`, `TODO`, `localStorage`, and `document.` in `code.js`; warns on `console.log`.
- Failed files are retried (default `max_retries_per_file: 1`) with the validation errors fed back to the model. On a hard failure, the run writes `logs/phase4_alert.json`.
- Writes files into `output/<plugin_slug>/` plus `TASK_LOG.md`, and the run log to `logs/phase4_<run_id>.json`.

### Phase 5 — Packaging and release preparation (`pipeline/phase5/run.py`)

- **Requires:** `GROQ_API_KEY`.
- Reads the latest `logs/phase4_*.json` and `results/prd.json`, audits the generated files, and uses a Groq-hosted model (`phase5.readme_model` / `metadata_model`, default `openai/gpt-oss-20b`) to write:
  - `output/<plugin_slug>/README.md` (with Figma Desktop install steps),
  - `pipeline_meta/<slug>_<timestamp>/plugin_metadata.json` (tagline, description, tags),
  - `pipeline_meta/<slug>_<timestamp>/community_assets.json` (community listing asset spec; no images are generated).
- Writes `output/<plugin_slug>/release_manifest.json` and builds `output/<slug>_v<version>.zip` containing `manifest.json`, `code.js`, `ui.html` (if present), `README.md`, and `release_manifest.json`.

### Credentials summary

| Variable | Used by | Source |
|---|---|---|
| `APIFY_API_TOKEN` | Phase 1 | [Apify](https://console.apify.com/account/integrations) (must be able to run the configured actor) |
| `GROQ_API_KEY` | Phases 1, 2, 3, 5 | [Groq Console](https://console.groq.com/keys) |
| `NVIDIA_API_KEY` | Phase 4 | [NVIDIA API Catalog](https://build.nvidia.com/) (NIM endpoint `https://integrate.api.nvidia.com/v1`) |

No OpenAI key is needed: the OpenAI Python client is used only as the HTTP client for the NVIDIA-compatible endpoint. `python-dotenv` loads `.env` at the start of each phase.

---

## Configuration

Everything is in [`config.yaml`](config.yaml):

- `scraper` — Apify actor ID, search queries, max plugins, category, sort order.
- `trends` — Google Trends geo and timeframe.
- `scoring` — LLM complexity model, weights (`installs: 0.40`, `likes: 0.30`, `trend_score: 0.30`), `complexity_threshold`, `min_score`, candidate limits, reuse of previous analysis.
- `opportunity_filters` — max installs, max complexity, minimum description length, reject keywords.
- `output` — `top_n`, JSON/Markdown report switches.
- `phase2` — enrichment/scoring models, candidate limits, confidence threshold, web-search toggle.
- `phase3` — PRD model, token limit, cost rates.
- `phase4` — code-generation model, API base URL, timeouts, rate limit, retry count, `output_dir`.
- `phase5` — README/metadata models, version, `output_dir`, `pipeline_meta_dir`.

Model names, thresholds, and endpoints are data in `config.yaml`; check that the configured Groq/NVIDIA models are still available before a run.

---

## Project structure

```text
Auto-PluginS/
├── config.yaml                 # Pipeline configuration (models, weights, filters, paths)
├── requirements.txt            # pip dependencies
├── pyproject.toml              # project metadata + uv dependencies
├── .env.example                # APIFY_API_TOKEN, GROQ_API_KEY, NVIDIA_API_KEY
├── pipeline/
│   ├── phase1/ … phase5/       # run.py entry point for each phase
│   ├── scrapers/apify_scraper.py
│   ├── trends/google_trends.py
│   ├── enrichment/web_enricher.py
│   ├── filters/hard_filters.py
│   ├── agents/                 # selector, prd_generator, task_planner, code_generator,
│   │                           # package_builder, metadata_generator, readme_generator
│   ├── validators/static_validator.py
│   ├── db/database.py          # SQLite schema, scoring persistence, Groq scoring
│   └── utils/                  # logger, report
├── reference/
│   ├── FIGMA_INSTRUCTIONS.md   # Figma sandbox rules and coding standards
│   └── figma_api_reference.yaml
├── flow/                       # per-phase design notes (00_overview.md … 05_phase5_packaging.md)
├── examples/
│   ├── sample_plugin/          # hand-written reference fixture (NOT LLM-generated)
│   └── verify_sample.py        # offline validator run (no API keys)
├── tests/
│   └── test_sample_validator.py # offline unit tests for sample contract + static validator
├── data/pipeline.db            # tracked SQLite cache of 636 scraped plugin ideas
└── README.md
```

Runtime outputs (`results/`, `output/`, `logs/`, `pipeline_meta/`) are created next to this file and ignored by git.

---

## Getting started

**Prerequisites:** Python 3.12 (`.python-version` is `3.12`; `pyproject.toml` requires `>=3.12`) and an Apify/Groq/NVIDIA key set as described above.

### 1. Clone and install

```bash
git clone https://github.com/MohitRawat017/Auto-PluginS.git
cd Auto-PluginS
```

**Windows (PowerShell):**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**Linux / macOS:**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add APIFY_API_TOKEN, GROQ_API_KEY, NVIDIA_API_KEY
```

**uv alternative:**

```bash
uv sync
```

`requirements.txt` and `pyproject.toml` both list the runtime dependencies (`apify-client`, `groq`, `openai`, `httpx`, `PyYAML`, `python-dotenv`, `pytrends`, `esprima2`).

### 2. Configure `.env`

```env
APIFY_API_TOKEN=your_apify_token
GROQ_API_KEY=your_groq_key
NVIDIA_API_KEY=your_nvidia_key
```

Never commit `.env`.

---

## Running the pipeline

Run the phases in order from the repository root:

```bash
python -m pipeline.phase1.run    # → results/output.json, results/report.md
python -m pipeline.phase2.run    # → results/selected_idea.json
python -m pipeline.phase3.run    # → results/prd.json, results/prd.md
python -m pipeline.phase4.run    # → output/<plugin_slug>/, logs/phase4_<run_id>.json
python -m pipeline.phase5.run    # → output/<plugin_slug>_v0.1.0.zip, pipeline_meta/<slug>_<timestamp>/
```

Each command prints its result path or an alert path. If a phase stops, check `logs/phase*_alert.json`. Note that running the pipeline phases makes live requests to Apify, Groq, and NVIDIA NIM using your `.env` credentials; for an offline check without API keys, run `examples/verify_sample.py` or the unit test suite below.

---

## Offline example (no API keys)

[`examples/sample_plugin/`](examples/sample_plugin/) is a small, hand-written Figma plugin that follows the same file contract Phase 4 produces:

- `manifest.json` — `id: "PLUGIN_ID_PLACEHOLDER"`, `api: "1.0.0"`, `main: "code.js"`, `ui: "ui.html"`, `editorType: ["figma"]`
- `code.js` — main-thread code that creates N rectangles, selects them, and zooms to them
- `ui.html` — UI with a count input, Create button, and Cancel button

It is **not** LLM-generated output (generated runs are written under `output/<plugin_slug>/`); it is a **hand-written reference fixture** so visitors can inspect the expected contract and exercise the validator without credentials.

Validate it with the pipeline's own static validator (note that `verify_sample.py` expects `"id": "PLUGIN_ID_PLACEHOLDER"`):

```bash
pip install -r requirements.txt   # provides esprima2
python examples/verify_sample.py
```

Expected result: `manifest.json: PASS`, `code.js: PASS`, `ui.html: PASS`.

To load this sample plugin in Figma Desktop:
1. Create a plugin shell via **Plugins → Development → New plugin…** and copy the numeric plugin ID Figma assigns.
2. Replace `"PLUGIN_ID_PLACEHOLDER"` in `examples/sample_plugin/manifest.json` with that numeric ID (do not commit your personal ID back to the repo, since `verify_sample.py` checks for `"PLUGIN_ID_PLACEHOLDER"`).
3. Open **Plugins → Development → Import plugin from manifest…**, select `examples/sample_plugin/manifest.json`, and run **Sample Rectangle Creator**.

---

## Installing and using a generated plugin

A Phase 5 release contains `output/<plugin_slug>/` (LLM-generated `code.js`/`ui.html` plus deterministic `manifest.json`) and `output/<plugin_slug>_v<version>.zip`:

1. Unzip the release (or use the `output/<plugin_slug>/` folder directly).
2. In Figma Desktop, create a plugin via **Plugins → Development → New plugin…** to obtain a real Figma plugin ID (or assign one during Community publishing), and replace `"PLUGIN_ID_PLACEHOLDER"` in `manifest.json` with that ID. (`"PLUGIN_ID_PLACEHOLDER"` is an internal validator sentinel required during Phase 4, not an importable Figma plugin ID.)
3. Open **Plugins → Development → Import plugin from manifest…** and select `manifest.json`.
4. Run the plugin from **Plugins → Development → [plugin name]**.
5. For Community publishing, use `pipeline_meta/<slug>_<timestamp>/plugin_metadata.json` and `community_assets.json` as listing copy/spec; the pipeline does not produce icon or screenshot images.

---

## Testing and checks

Run the offline unit test suite (exercises the hand-written sample contract, message handling, deterministic manifest builder, and static validator without API keys):

```bash
python -m unittest discover -s tests -v
```

You can also validate the sample fixture directly with `python examples/verify_sample.py`. Full phases 1–5 were not run during the documentation review (no API keys); the live pipeline depends on external services and quotas.

---

## Limitations

- **External keys and quotas:** Phase 1 needs an Apify actor run plus Groq; Phase 4 needs NVIDIA NIM access. Model IDs in `config.yaml` can be deprecated by providers.
- **Sequential files only:** Phases read fixed paths under `results/` and `logs/`; there is no per-run project directory or resume command beyond rerunning phases.
- **Static validation only:** `esprima2` checks syntax and a small pattern list; it cannot prove the generated plugin runs correctly in Figma. No Figma runtime test is automated.
- **Placeholder plugin ID:** Generated and sample manifests use `"PLUGIN_ID_PLACEHOLDER"` as an internal sentinel enforced by `static_validator.py`. Replace it with a Figma-issued numeric ID before importing into Figma Desktop or publishing.
- **No generated images:** `community_assets.json` is a specification; icons and screenshots are not created.
- **Tracked SQLite cache:** `data/pipeline.db` contains 636 plugin idea rows from earlier discovery runs; with `reuse_previous_analysis: true` the pipeline can reuse those cached analyses.
- **Untrusted LLM output:** Review generated code and metadata before publishing; the pipeline includes blocking patterns and retries, not a security audit.

---

## License

MIT — see [LICENSE](LICENSE).
