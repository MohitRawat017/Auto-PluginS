import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.agents.selector import build_brief, score_idea, select_winner
from pipeline.enrichment.web_enricher import EMPTY_ENRICHMENT, enrich_idea
from pipeline.filters.hard_filters import apply_hard_filters, utc_now


def load_config(path: str = "config.yaml") -> dict[str, Any]:
    import yaml

    with open(path, "r", encoding="utf-8") as config_file:
        return yaml.safe_load(config_file)


def run_phase2(
    *,
    ideas: list[dict[str, Any]],
    config: dict[str, Any],
    groq_api_key: str | None = None,
    client: Any | None = None,
    run_id: str | None = None,
    results_dir: str = "results",
    logs_dir: str = "logs",
    write_files: bool = True,
) -> dict[str, Any] | None:
    run_id = run_id or datetime.now(timezone.utc).isoformat(timespec="seconds")
    phase_cfg = config.get("phase2", {})
    hard_filter_cfg = {
        **(config.get("opportunity_filters") or {}),
        **(phase_cfg.get("hard_filters") or {}),
    }
    model_cfg = phase_cfg.get("models", {})
    scoring_model = str(model_cfg.get("scoring", "openai/gpt-oss-20b"))
    enrichment_model = str(model_cfg.get("enrichment", "groq/compound-mini"))
    max_output_tokens = int(phase_cfg.get("max_output_tokens", 300))
    brief_max_output_tokens = int(phase_cfg.get("brief_max_output_tokens", 600))
    max_scoring_candidates = int(phase_cfg.get("max_scoring_candidates", 5))
    max_enrichment_candidates = int(phase_cfg.get("max_enrichment_candidates", 3))
    confidence_threshold = float(
        phase_cfg.get("scoring_confidence_threshold", 6.5)
    )
    web_search_enabled = bool(phase_cfg.get("web_search_enabled", False))

    survivors, decisions = apply_hard_filters(ideas, hard_filter_cfg)
    survivors = sorted(
        survivors,
        key=lambda idea: (
            -float(idea.get("combined_score") or 0),
            -int(idea.get("install_count") or 0),
            str(idea.get("name") or "").lower(),
        ),
    )
    scoring_candidates = survivors[: max(0, max_scoring_candidates)]
    for idea in survivors[max(0, max_scoring_candidates) :]:
        decisions.append(
            {
                "stage": "candidate_cap",
                "idea": idea.get("name", ""),
                "decision": "not_scored",
                "reason": "max_scoring_candidates",
                "timestamp": utc_now(),
            }
        )

    if not scoring_candidates:
        return _finish_alert(
            run_id=run_id,
            reason="no_candidates_after_hard_filters",
            input_count=len(ideas),
            decisions=decisions,
            results_dir=results_dir,
            logs_dir=logs_dir,
            write_files=write_files,
        )

    client = client or _create_groq_client(groq_api_key)
    enrichments: dict[str, dict[str, Any]] = {}
    enriched_count = 0
    for index, idea in enumerate(scoring_candidates):
        name = str(idea.get("name") or "")
        if not web_search_enabled:
            enrichments[name] = dict(EMPTY_ENRICHMENT)
            decisions.append(
                {
                    "stage": "enrichment",
                    "idea": name,
                    "decision": "skipped",
                    "reason": "web_search_disabled",
                    "timestamp": utc_now(),
                }
            )
            continue
        if index >= max_enrichment_candidates:
            enrichments[name] = dict(EMPTY_ENRICHMENT)
            decisions.append(
                {
                    "stage": "enrichment",
                    "idea": name,
                    "decision": "skipped",
                    "reason": "max_enrichment_candidates",
                    "timestamp": utc_now(),
                }
            )
            continue

        try:
            enrichment = enrich_idea(
                client=client,
                idea=idea,
                model=enrichment_model,
                max_tokens=max_output_tokens,
                search_country=phase_cfg.get("search_country"),
            )
            enriched_count += 1
            decisions.append(
                {
                    "stage": "enrichment",
                    "idea": name,
                    "decision": "enriched",
                    "pain_points": enrichment["pain_points"],
                    "missing_features": enrichment["missing_features"],
                    "timestamp": utc_now(),
                }
            )
        except Exception as exc:
            enrichment = dict(EMPTY_ENRICHMENT)
            decisions.append(
                {
                    "stage": "enrichment",
                    "idea": name,
                    "decision": "failed",
                    "reason": str(exc),
                    "timestamp": utc_now(),
                }
            )
        enrichments[name] = enrichment

    scored_ideas: list[dict[str, Any]] = []
    for idea in scoring_candidates:
        name = str(idea.get("name") or "")
        try:
            scores = score_idea(
                client=client,
                idea=idea,
                enrichment=enrichments.get(name, EMPTY_ENRICHMENT),
                model=scoring_model,
                max_tokens=max_output_tokens,
            )
        except Exception as exc:
            decisions.append(
                {
                    "stage": "scoring",
                    "idea": name,
                    "decision": "failed",
                    "reason": str(exc),
                    "timestamp": utc_now(),
                }
            )
            continue

        scored = dict(idea)
        scored["phase2_scores"] = scores
        scored["phase2_score"] = scores["weighted_score"]
        scored_ideas.append(scored)
        decisions.append(
            {
                "stage": "scoring",
                "idea": name,
                "decision": "scored",
                "scores": scores,
                "enrichment_used": bool(enrichments.get(name, {}).get("pain_points")),
                "timestamp": utc_now(),
            }
        )

    if not scored_ideas:
        return _finish_alert(
            run_id=run_id,
            reason="no_candidates_scored",
            input_count=len(ideas),
            decisions=decisions,
            results_dir=results_dir,
            logs_dir=logs_dir,
            write_files=write_files,
        )

    selection = select_winner(
        client=client,
        scored_ideas=scored_ideas,
        model=scoring_model,
        max_tokens=max_output_tokens,
    )
    selected = next(
        idea for idea in scored_ideas if idea["name"] == selection["selected"]
    )
    if float(selected["phase2_score"]) < confidence_threshold:
        decisions.append(
            {
                "stage": "selection",
                "idea": selected["name"],
                "decision": "rejected",
                "reason": "below_confidence_threshold",
                "weighted_score": selected["phase2_score"],
                "threshold": confidence_threshold,
                "timestamp": utc_now(),
            }
        )
        return _finish_alert(
            run_id=run_id,
            reason="below_confidence_threshold",
            input_count=len(ideas),
            decisions=decisions,
            results_dir=results_dir,
            logs_dir=logs_dir,
            write_files=write_files,
        )

    selected_enrichment = enrichments.get(selected["name"], EMPTY_ENRICHMENT)
    brief = build_brief(
        client=client,
        selected_idea=selected,
        enrichment=selected_enrichment,
        selection_reason=selection["reason"],
        model=scoring_model,
        max_tokens=brief_max_output_tokens,
    )
    selected_output = _selected_output(
        run_id=run_id,
        selected=selected,
        brief=brief,
        enrichment=selected_enrichment,
        selection_reason=selection["reason"],
    )
    decisions.append(
        {
            "stage": "selection",
            "idea": selected["name"],
            "decision": "selected",
            "reason": selection["reason"],
            "weighted_score": selected["phase2_score"],
            "timestamp": utc_now(),
        }
    )

    log = _audit_log(
        run_id=run_id,
        input_count=len(ideas),
        decisions=decisions,
        outcome="success",
        selected=selected["name"],
        enriched_count=enriched_count,
        scored_count=len(scored_ideas),
    )
    if write_files:
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        _write_json(Path(results_dir) / "selected_idea.json", selected_output)
        _write_json(_log_path(logs_dir, run_id), log)

    return selected_output


def _create_groq_client(groq_api_key: str | None) -> Any:
    api_key = groq_api_key or os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GROQ_API_KEY in environment/.env")
    from groq import Groq

    return Groq(api_key=api_key)


def _selected_output(
    *,
    run_id: str,
    selected: dict[str, Any],
    brief: dict[str, Any],
    enrichment: dict[str, Any],
    selection_reason: str,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "name": selected.get("name", ""),
        "description": selected.get("description", ""),
        "category": selected.get("category", ""),
        "install_count": int(selected.get("install_count") or 0),
        "like_count": int(selected.get("like_count") or 0),
        "complexity_score": selected.get("complexity_score"),
        "phase1_score": float(selected.get("combined_score") or 0),
        "phase2_score": float(selected.get("phase2_score") or 0),
        "target_user": brief["target_user"],
        "problem_statement": brief["problem_statement"],
        "key_features": brief["key_features"],
        "differentiation_angle": brief["differentiation_angle"],
        "monetization_hypothesis": brief["monetization_hypothesis"],
        "build_scope": brief["build_scope"],
        "pain_points": enrichment.get("pain_points", []),
        "missing_features": enrichment.get("missing_features", []),
        "competitor_weaknesses": enrichment.get("competitor_weaknesses", []),
        "demand_signals": enrichment.get("demand_signals", ""),
        "selection_reason": selection_reason,
        "phase2_scores": selected.get("phase2_scores", {}),
    }


def _finish_alert(
    *,
    run_id: str,
    reason: str,
    input_count: int,
    decisions: list[dict[str, Any]],
    results_dir: str,
    logs_dir: str,
    write_files: bool,
) -> None:
    log = _audit_log(
        run_id=run_id,
        input_count=input_count,
        decisions=decisions,
        outcome="alert",
        selected=None,
        enriched_count=0,
        scored_count=sum(1 for item in decisions if item.get("decision") == "scored"),
    )
    alert = {
        "run_id": run_id,
        "phase": 2,
        "status": "alert",
        "reason": reason,
        "timestamp": utc_now(),
    }
    if write_files:
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        _write_json(_log_path(logs_dir, run_id), log)
        _write_json(Path(logs_dir) / "phase2_alert.json", alert)
    return None


def _audit_log(
    *,
    run_id: str,
    input_count: int,
    decisions: list[dict[str, Any]],
    outcome: str,
    selected: str | None,
    enriched_count: int,
    scored_count: int,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "phase": 2,
        "input_ideas": input_count,
        "summary": {
            "hard_filtered": sum(
                1
                for item in decisions
                if item.get("stage") == "hard_filter"
                and item.get("decision") == "rejected"
            ),
            "enriched": enriched_count,
            "scored": scored_count,
            "selected": selected,
            "outcome": outcome,
        },
        "decisions": decisions,
    }


def _log_path(logs_dir: str, run_id: str) -> Path:
    safe_run_id = run_id.replace(":", "-")
    return Path(logs_dir) / f"phase2_{safe_run_id}.json"


def _write_json(path: Path, data: dict[str, Any] | list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8") as output_file:
        json.dump(data, output_file, ensure_ascii=False, indent=2)


def main() -> None:
    load_dotenv()
    config = load_config()
    with open("results/output.json", "r", encoding="utf-8") as input_file:
        ideas = json.load(input_file)
    selected = run_phase2(
        ideas=ideas,
        config=config,
        groq_api_key=os.getenv("GROQ_API_KEY"),
    )
    if selected is None:
        print("Phase 2 stopped. See logs/phase2_alert.json")
        return
    print(f"Phase 2 complete. Selected: {selected['name']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Phase 2 failed: {exc}", file=sys.stderr)
        raise
