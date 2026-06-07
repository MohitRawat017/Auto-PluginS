import json
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

from db.database import Database
from scrapers.apify_scraper import fetch_plugins_from_apify
from trends.google_trends import get_trend_scores_for_plugins
from utils.report import generate_report


def load_config():
    import yaml

    with open("config.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    load_dotenv()

    config = load_config()
    scraper_cfg = config["scraper"]
    trends_cfg = config.get("trends", {})
    scoring_cfg = config["scoring"]
    output_cfg = config["output"]
    opportunity_filters = config.get("opportunity_filters", {})

    apify_token = os.getenv("APIFY_API_TOKEN")
    groq_api_key = os.getenv("GROQ_API_KEY")

    if not apify_token:
        raise RuntimeError("Missing APIFY_API_TOKEN in environment/.env")
    if not groq_api_key:
        raise RuntimeError("Missing GROQ_API_KEY in environment/.env")

    run_id = datetime.now(timezone.utc).isoformat(timespec="seconds")

    db = Database(db_path="db/pipeline.db")
    db.ensure_schema()

    plugins = fetch_plugins_from_apify(
        apify_token=apify_token,
        actor_id=str(scraper_cfg.get("actor_id", "")) or None,
        max_plugins=int(scraper_cfg["max_plugins"]),
        category=str(scraper_cfg["category"]),
        sort_by=str(scraper_cfg["sort_by"]),
        search_queries=[
            str(query) for query in scraper_cfg.get("search_queries", ["figma plugin"])
        ],
        resource_type=str(scraper_cfg.get("resource_type", "plugin")),
    )

    plugins = get_trend_scores_for_plugins(
        plugins,
        geo=str(trends_cfg.get("geo", "US")),
        timeframe=str(trends_cfg.get("timeframe", "today 3-m")),
    )

    # Groq complexity scoring + filtering + persist
    db.score_and_persist_with_groq(
        groq_api_key=groq_api_key,
        plugins=plugins,
        run_id=run_id,
        complexity_threshold=int(scoring_cfg["complexity_threshold"]),
        weights=scoring_cfg.get("weights", {}),
        model=str(scoring_cfg.get("llm_model", "openai/gpt-oss-20b")),
        max_llm_candidates=int(scoring_cfg.get("max_llm_candidates", 20)),
        max_output_tokens=int(scoring_cfg.get("max_output_tokens", 500)),
        reuse_previous_analysis=bool(
            scoring_cfg.get("reuse_previous_analysis", True)
        ),
        opportunity_filters=opportunity_filters,
    )

    top = generate_report(
        db=db,
        run_id=run_id,
        top_n=int(output_cfg["top_n"]),
        min_score=float(scoring_cfg["min_score"]),
        save_json=bool(output_cfg.get("save_json", True)),
        save_markdown=bool(output_cfg.get("save_markdown", True)),
        opportunity_filters=opportunity_filters,
    )

    # A small console confirmation for manual runs
    print(f"Phase 1 complete. Generated {len(top)} top ideas for run_id={run_id}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Phase 1 failed: {e}", file=sys.stderr)
        raise
