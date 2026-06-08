import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.agents.prd_generator import generate_prd, match_figma_api


def load_config(path: str = "config.yaml") -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_phase3(
    *,
    idea: dict[str, Any],
    config: dict[str, Any],
    client: Any | None = None,
    run_id: str | None = None,
    results_dir: str = "results",
    logs_dir: str = "logs",
    reference_path: str = "reference/figma_api_reference.yaml",
    write_files: bool = True,
) -> dict[str, Any] | None:
    run_id = run_id or datetime.now(timezone.utc).isoformat(timespec="seconds")
    phase_cfg = config.get("phase3", {})
    model = str(phase_cfg.get("model", "openai/gpt-oss-120b"))
    max_tokens = int(phase_cfg.get("max_output_tokens", 1500))
    model_rates = phase_cfg.get("model_rates", {})
    input_rate = float(model_rates.get("input_per_million", 0.15))
    output_rate = float(model_rates.get("output_per_million", 0.60))

    try:
        with open(reference_path, "r", encoding="utf-8") as f:
            reference = yaml.safe_load(f)
        patterns = reference.get("figma_api_patterns", [])
    except Exception as exc:
        return _alert(
            run_id=run_id, reason=f"reference_load_failed: {exc}",
            logs_dir=logs_dir, write_files=write_files,
        )

    key_features = idea.get("key_features") or []
    matched_patterns, api_methods = match_figma_api(key_features, patterns)

    client = client or _create_groq_client()

    try:
        data, tokens = generate_prd(
            client=client,
            idea=idea,
            api_methods=api_methods,
            model=model,
            max_tokens=max_tokens,
        )
    except Exception as exc:
        return _alert(
            run_id=run_id, reason=f"prd_generation_failed: {exc}",
            logs_dir=logs_dir, write_files=write_files,
        )

    prd_json = {
        "run_id": run_id,
        "plugin_name": data["plugin_name"],
        "problem": data["problem"],
        "target_user": data["target_user"],
        "features": data["features"],
        "acceptance_criteria": data["acceptance_criteria"],
        "figma_api_surface": data["figma_api_surface"],
        "out_of_scope": data["out_of_scope"],
        "build_notes": data["build_notes"],
    }

    cost_estimate = (
        tokens["input"] / 1_000_000 * input_rate
        + tokens["output"] / 1_000_000 * output_rate
    )
    log = {
        "run_id": run_id,
        "phase": 3,
        "input": "selected_idea.json",
        "model": model,
        "figma_api_patterns_matched": matched_patterns,
        "api_methods_included": len(api_methods),
        "features_generated": {
            "p0": len(data["features"].get("p0", [])),
            "p1": len(data["features"].get("p1", [])),
            "p2": len(data["features"].get("p2", [])),
        },
        "acceptance_criteria_count": len(data["acceptance_criteria"]),
        "tokens_used": tokens,
        "cost_usd_estimate": round(cost_estimate, 6),
        "output_files": ["results/prd.md", "results/prd.json"],
        "outcome": "success",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    if write_files:
        Path(results_dir).mkdir(parents=True, exist_ok=True)
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        _write_json(Path(results_dir) / "prd.json", prd_json)
        Path(results_dir, "prd.md").write_text(
            data["prd_markdown"], encoding="utf-8"
        )
        safe = run_id.replace(":", "-")
        _write_json(Path(logs_dir) / f"phase3_{safe}.json", log)

    return prd_json


def _create_groq_client() -> Any:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GROQ_API_KEY in environment/.env")
    from groq import Groq
    return Groq(api_key=api_key)


def _alert(
    *,
    run_id: str,
    reason: str,
    logs_dir: str,
    write_files: bool,
) -> None:
    alert = {
        "run_id": run_id,
        "phase": 3,
        "status": "alert",
        "reason": reason,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if write_files:
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        _write_json(Path(logs_dir) / "phase3_alert.json", alert)
    return None


def _write_json(path: Path, data: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    load_dotenv()
    config = load_config()
    with open("results/selected_idea.json", "r", encoding="utf-8") as f:
        idea = json.load(f)
    result = run_phase3(idea=idea, config=config)
    if result is None:
        print("Phase 3 stopped. See logs/phase3_alert.json")
        return
    print(f"Phase 3 complete. PRD written for: {result['plugin_name']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Phase 3 failed: {exc}", file=sys.stderr)
        raise
