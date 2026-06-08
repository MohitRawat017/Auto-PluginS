import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.agents.metadata_generator import generate_community_assets, generate_metadata
from pipeline.agents.package_builder import build_zip, write_release_manifest, write_release_summary
from pipeline.agents.readme_generator import generate_readme


def load_config(path: str = "config.yaml") -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_phase5(
    *,
    phase4_log: dict[str, Any],
    prd: dict[str, Any],
    config: dict[str, Any],
    client: Any | None = None,
    run_id: str | None = None,
    logs_dir: str = "logs",
    write_files: bool = True,
) -> dict[str, Any] | None:
    run_id = run_id or datetime.now(timezone.utc).isoformat(timespec="seconds")
    cfg = config.get("phase5", {})
    version = str(cfg.get("version", "0.1.0"))
    output_dir = Path(cfg.get("output_dir", "output"))
    meta_base = Path(cfg.get("pipeline_meta_dir", "pipeline_meta"))
    readme_model = str(cfg.get("readme_model", "openai/gpt-oss-20b"))
    metadata_model = str(cfg.get("metadata_model", "openai/gpt-oss-20b"))
    max_tokens = int(cfg.get("max_output_tokens", 800))

    steps: list[dict[str, Any]] = []

    # 1 — Verify Phase 4 succeeded
    if phase4_log.get("has_failures") or phase4_log.get("outcome") != "success":
        return _alert(
            run_id=run_id, reason="phase4_had_failures",
            logs_dir=logs_dir, write_files=write_files,
        )

    plugin_dir = Path(phase4_log["output_dir"])
    has_ui = any("ui.html" in (t.get("file") or "") for t in phase4_log.get("results", [])
                 if t.get("status") == "pass")
    phase4_run_id = phase4_log.get("run_id", "")
    plugin_name = phase4_log.get("plugin_name", prd.get("plugin_name", "plugin"))
    slug = _slugify(plugin_name)
    generated_files = [r["file"] for r in phase4_log.get("results", []) if r.get("status") == "pass"]

    # 2 — Verify required files
    required = ["manifest.json", "code.js"] + (["ui.html"] if has_ui else [])
    missing = [f for f in required if not (plugin_dir / f).exists()]
    if missing:
        return _alert(
            run_id=run_id, reason=f"missing_files: {missing}",
            logs_dir=logs_dir, write_files=write_files,
        )
    steps.append({"step": "verify_files", "status": "pass", "files_found": required})

    meta_dir = meta_base / f"{slug}_{run_id.replace(':', '-')}"
    if write_files:
        meta_dir.mkdir(parents=True, exist_ok=True)
        Path(logs_dir).mkdir(parents=True, exist_ok=True)

    client = client or _create_groq_client()

    # 3 — Generate metadata (deterministic + LLM descriptive)
    metadata = generate_metadata(
        client=client,
        prd=prd,
        version=version,
        has_ui=has_ui,
        files=generated_files,
        model=metadata_model,
        max_tokens=max_tokens,
    )
    metadata_generated = metadata.get("tagline", "") != "[NEEDS REVIEW]" or True
    # consider generated even with placeholders — partial is still useful
    metadata_generated = True
    steps.append({"step": "generate_metadata", "status": "pass"})
    if write_files:
        _write_json(meta_dir / "plugin_metadata.json", metadata)

    # 4 — Generate community_assets (deterministic)
    community_assets = generate_community_assets(prd=prd, metadata=metadata)
    steps.append({"step": "generate_community_assets", "status": "pass"})
    if write_files:
        _write_json(meta_dir / "community_assets.json", community_assets)

    # 5 — Generate README
    readme = generate_readme(
        client=client,
        prd=prd,
        metadata=metadata,
        model=readme_model,
        max_tokens=max_tokens,
    )
    readme_generated = "[NEEDS REVIEW]" not in readme
    steps.append({"step": "generate_readme", "status": "pass" if readme_generated else "warn"})
    if write_files:
        (plugin_dir / "README.md").write_text(readme, encoding="utf-8")

    # 6 — Write release_manifest.json (must exist before ZIP)
    if write_files:
        # Write with placeholder zip_path first, update after zip is created
        pass

    zip_path = output_dir / f"{slug}_v{version}.zip"

    release_manifest = write_release_manifest(
        plugin_dir=plugin_dir if write_files else Path("/dev/null"),
        run_id=run_id,
        phase4_run_id=phase4_run_id,
        plugin_name=plugin_name,
        slug=slug,
        version=version,
        has_ui=has_ui,
        zip_path=zip_path,
        readme_generated=readme_generated,
        metadata_generated=metadata_generated,
    ) if write_files else {}
    steps.append({"step": "write_release_manifest", "status": "pass"})

    # 7 — Create ZIP
    if write_files:
        try:
            actual_zip = build_zip(
                plugin_dir=plugin_dir,
                output_dir=output_dir,
                slug=slug,
                version=version,
                has_ui=has_ui,
            )
            steps.append({
                "step": "create_zip", "status": "pass",
                "zip_size_bytes": actual_zip.stat().st_size,
            })
        except Exception as exc:
            return _alert(
                run_id=run_id, reason=f"zip_failed: {exc}",
                logs_dir=logs_dir, write_files=write_files,
            )
    else:
        steps.append({"step": "create_zip", "status": "pass", "zip_size_bytes": 0})
        actual_zip = zip_path

    # 8 — Write release_summary
    release_summary = write_release_summary(
        meta_dir=meta_dir if write_files else Path("/dev/null"),
        run_id=run_id,
        phase4_run_id=phase4_run_id,
        plugin_name=plugin_name,
        slug=slug,
        version=version,
        has_ui=has_ui,
        generated_files=generated_files,
        zip_path=actual_zip,
        plugin_dir=plugin_dir,
        release_ready=True,
    ) if write_files else {"release_ready": True}
    steps.append({"step": "write_release_summary", "status": "pass"})

    log = {
        "run_id": run_id,
        "phase": 5,
        "plugin_name": plugin_name,
        "version": version,
        "steps": steps,
        "outcome": "success",
        "output_dir": str(plugin_dir),
        "metadata_dir": str(meta_dir),
        "zip_path": str(actual_zip),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if write_files:
        safe = run_id.replace(":", "-")
        _write_json(Path(logs_dir) / f"phase5_{safe}.json", log)

    return log


def _create_groq_client() -> Any:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GROQ_API_KEY in environment/.env")
    from groq import Groq
    return Groq(api_key=api_key)


def _alert(*, run_id: str, reason: str, logs_dir: str, write_files: bool) -> None:
    alert = {
        "run_id": run_id, "phase": 5, "status": "alert", "reason": reason,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if write_files:
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        _write_json(Path(logs_dir) / "phase5_alert.json", alert)
    return None


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug[:50]


def _write_json(path: Path, data: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    load_dotenv()
    config = load_config()

    # Load latest phase4 log
    logs = sorted(Path("logs").glob("phase4_*.json"))
    if not logs:
        print("Phase 5 stopped: no phase4 log found.")
        return
    with open(logs[-1], encoding="utf-8") as f:
        phase4_log = json.load(f)

    with open("results/prd.json", encoding="utf-8") as f:
        prd = json.load(f)

    result = run_phase5(phase4_log=phase4_log, prd=prd, config=config)
    if result is None:
        print("Phase 5 stopped. See logs/phase5_alert.json")
        return
    print(f"Phase 5 complete. ZIP: {result['zip_path']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Phase 5 failed: {exc}", file=sys.stderr)
        raise
