import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.agents.code_generator import generate_file
from pipeline.agents.task_planner import detect_has_ui, plan_tasks
from pipeline.utils.logger import close_logger, get_logger
from pipeline.validators.static_validator import validate


def load_config(path: str = "config.yaml") -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_phase4(
    *,
    prd: dict[str, Any],
    instructions: str,
    config: dict[str, Any],
    client: Any | None = None,
    run_id: str | None = None,
    logs_dir: str = "logs",
    write_files: bool = True,
) -> dict[str, Any] | None:
    run_id = run_id or datetime.now(timezone.utc).isoformat(timespec="seconds")
    phase_cfg = config.get("phase4", {})
    model = str(phase_cfg.get("model", "nvidia/nemotron-3-ultra-550b-a55b"))
    max_tokens = int(phase_cfg.get("max_output_tokens", 2000))
    output_dir = str(phase_cfg.get("output_dir", "output"))
    retry_on_failure = bool(phase_cfg.get("retry_on_failure", True))
    enable_thinking = bool(phase_cfg.get("enable_thinking", False))
    rpm = float(phase_cfg.get("rate_limit_rpm", 40))
    buffer = float(phase_cfg.get("rate_limit_buffer", 0.8))
    min_delay = 60.0 / (rpm * buffer)

    safe_run = run_id.replace(":", "-")
    logfile = str(Path(logs_dir) / f"phase4_debug_{safe_run}.log") if write_files else None
    log = get_logger(f"phase4:{safe_run}", logfile=logfile)
    log.info("Phase 4 starting — plugin=%r model=%s", prd.get("plugin_name", ""), model)
    log.info("Thinking mode: %s | rate-limit delay: %.2fs between calls",
             "ON" if enable_thinking else "OFF", min_delay)

    client = client or _create_nvidia_client(phase_cfg)

    # Plan tasks
    log.info("Detecting UI requirement and planning task list...")
    has_ui = detect_has_ui(prd)
    log.info("has_ui=%s (deterministic from PRD features)", has_ui)
    t0 = time.monotonic()
    try:
        tasks = plan_tasks(
            client=client, prd=prd, model=model,
            max_tokens=512, enable_thinking=enable_thinking,
        )
    except Exception as exc:
        log.error("Task planner failed: %s", exc)
        close_logger(log)
        return _alert(run_id=run_id, reason=f"task_planner_failed: {exc}",
                      logs_dir=logs_dir, write_files=write_files)
    log.info("Task list ready in %.1fs: %s",
             time.monotonic() - t0, [t["file"] for t in tasks])

    plugin_slug = _slugify(prd.get("plugin_name", "plugin"))
    plugin_dir = Path(output_dir) / plugin_slug

    if write_files:
        plugin_dir.mkdir(parents=True, exist_ok=True)
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        log.info("Output dir: %s", plugin_dir)

    context: dict[str, str] = {}
    results: list[dict[str, Any]] = []
    total_tokens: dict[str, int] = {"input": 0, "output": 0}

    for i, task in enumerate(tasks):
        filename = task["file"]
        if i > 0:
            log.info("Rate-limit sleep %.2fs...", min_delay)
            time.sleep(min_delay)

        log.info("[%d/%d] Generating %s ...", i + 1, len(tasks), filename)
        gen_start = time.monotonic()
        content, tokens, result = _generate_with_retry(
            client=client,
            filename=filename,
            prd=prd,
            instructions=instructions,
            task=task,
            context=context,
            model=model,
            max_tokens=max_tokens,
            retry_on_failure=retry_on_failure,
            enable_thinking=enable_thinking,
            has_ui=has_ui,
            log=log,
        )
        total_tokens["input"] += tokens.get("input", 0)
        total_tokens["output"] += tokens.get("output", 0)
        results.append(result)

        if write_files:
            suffix = ".failed" if result["status"] == "fail" else ""
            (plugin_dir / (filename + suffix)).write_text(content, encoding="utf-8")
            log.info("Wrote %s (%d chars) in %.1fs — status=%s",
                     filename + suffix, len(content),
                     time.monotonic() - gen_start, result["status"].upper())

        context[filename] = content

    has_failures = any(r["status"] == "fail" for r in results)

    if write_files:
        _write_task_log(plugin_dir, prd.get("plugin_name", ""), run_id, results)

    log.info("Phase 4 done — outcome=%s tokens(in=%d out=%d)",
             "ALERT" if has_failures else "SUCCESS",
             total_tokens["input"], total_tokens["output"])
    close_logger(log)

    result = {
        "run_id": run_id,
        "phase": 4,
        "plugin_name": prd.get("plugin_name", ""),
        "model": model,
        "api_provider": "nvidia_nim",
        "task_list": [t["file"] for t in tasks],
        "results": results,
        "has_failures": has_failures,
        "output_dir": str(plugin_dir),
        "outcome": "alert" if has_failures else "success",
        "total_tokens": total_tokens,
    }

    if write_files:
        safe = run_id.replace(":", "-")
        _write_json(Path(logs_dir) / f"phase4_{safe}.json", result)

    return result


def _generate_with_retry(
    *,
    client: Any,
    filename: str,
    prd: dict[str, Any],
    instructions: str,
    task: dict[str, Any],
    context: dict[str, str],
    model: str,
    max_tokens: int,
    retry_on_failure: bool,
    enable_thinking: bool = False,
    has_ui: bool = False,
    log: Any = None,
) -> tuple[str, dict[str, int], dict[str, Any]]:
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    total_tokens: dict[str, int] = {"input": 0, "output": 0}

    try:
        content, tokens = generate_file(
            client=client, filename=filename, prd=prd,
            instructions=instructions, task=task, context=context,
            model=model, max_tokens=max_tokens, enable_thinking=enable_thinking,
            has_ui=has_ui,
        )
    except Exception as exc:
        if log:
            log.error("  %s generation raised: %s", filename, exc)
        result = _file_result(filename, "fail", False, str(exc), {}, timestamp)
        return "", {"input": 0, "output": 0}, result

    total_tokens["input"] += tokens.get("input", 0)
    total_tokens["output"] += tokens.get("output", 0)

    passed, violations, layers = validate(filename, content, has_ui=has_ui)
    if passed:
        if log:
            log.info("  %s passed validation", filename)
        result = _file_result(filename, "pass", False, None, layers, timestamp, tokens=tokens)
        return content, total_tokens, result

    if log:
        log.warning("  %s failed validation: %s", filename, "; ".join(violations))

    if not retry_on_failure:
        result = _file_result(filename, "fail", False, violations, layers, timestamp, tokens=tokens)
        return content, total_tokens, result

    # Retry once
    if log:
        log.info("  Retrying %s with error context...", filename)
    try:
        content2, tokens2 = generate_file(
            client=client, filename=filename, prd=prd,
            instructions=instructions, task=task, context=context,
            model=model, max_tokens=max_tokens, retry_errors=violations,
            enable_thinking=enable_thinking, has_ui=has_ui,
        )
        total_tokens["input"] += tokens2.get("input", 0)
        total_tokens["output"] += tokens2.get("output", 0)
        passed2, violations2, layers2 = validate(filename, content2, has_ui=has_ui)
        status = "pass" if passed2 else "fail"
        if log:
            if passed2:
                log.info("  %s passed on retry", filename)
            else:
                log.warning("  %s still failing after retry: %s",
                            filename, "; ".join(violations2))
        result = _file_result(
            filename, status, True,
            f"first attempt: {'; '.join(violations)}",
            layers2, timestamp,
            tokens={
                "input": total_tokens["input"],
                "output": total_tokens["output"],
            },
        )
        return content2, total_tokens, result
    except Exception as exc:
        if log:
            log.error("  %s retry raised: %s", filename, exc)
        result = _file_result(filename, "fail", True, str(exc), layers, timestamp, tokens=total_tokens)
        return content, total_tokens, result


def _file_result(
    filename: str,
    status: str,
    retried: bool,
    retry_reason: Any,
    layers: dict[str, Any],
    timestamp: str,
    tokens: dict[str, int] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "file": filename,
        "status": status,
        "retried": retried,
        "validation_layers": layers,
        "timestamp": timestamp,
    }
    if retry_reason:
        result["retry_reason"] = retry_reason
    if tokens:
        result["tokens"] = tokens
    return result


def _write_task_log(
    plugin_dir: Path,
    plugin_name: str,
    run_id: str,
    results: list[dict[str, Any]],
) -> None:
    lines = [
        f"# Task Log — {plugin_name}",
        f"Run: {run_id}",
        "",
        "| File | Status | Retried | Notes |",
        "|---|---|---|---|",
    ]
    for r in results:
        retried = "Yes" if r["retried"] else "No"
        notes = r.get("retry_reason") or "None"
        lines.append(f"| {r['file']} | {r['status'].upper()} | {retried} | {notes} |")

    has_failures = any(r["status"] == "fail" for r in results)
    lines += ["", "Plugin ready for Phase 5 review." if not has_failures
              else "WARNING: Some files failed validation — review .failed files."]

    (plugin_dir / "TASK_LOG.md").write_text("\n".join(lines), encoding="utf-8")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug[:50]


def _create_nvidia_client(phase_cfg: dict[str, Any]) -> Any:
    api_key = os.getenv("NVIDIA_API_KEY")
    if not api_key:
        raise RuntimeError("Missing NVIDIA_API_KEY in environment/.env")
    import httpx
    from openai import OpenAI
    read_timeout = float(phase_cfg.get("request_timeout_seconds", 300))
    return OpenAI(
        base_url=phase_cfg.get("api_base", "https://integrate.api.nvidia.com/v1"),
        api_key=api_key,
        http_client=httpx.Client(
            timeout=httpx.Timeout(connect=30.0, read=read_timeout, write=30.0, pool=30.0)
        ),
    )


def _alert(*, run_id: str, reason: str, logs_dir: str, write_files: bool) -> None:
    alert = {
        "run_id": run_id, "phase": 4, "status": "alert", "reason": reason,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if write_files:
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        _write_json(Path(logs_dir) / "phase4_alert.json", alert)
    return None


def _write_json(path: Path, data: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    load_dotenv()
    config = load_config()
    with open("results/prd.json", "r", encoding="utf-8") as f:
        prd = json.load(f)
    with open("reference/FIGMA_INSTRUCTIONS.md", "r", encoding="utf-8") as f:
        instructions = f.read()
    result = run_phase4(prd=prd, instructions=instructions, config=config)
    if result is None:
        print("Phase 4 stopped. See logs/phase4_alert.json")
        return
    status = "with failures" if result["has_failures"] else "successfully"
    print(f"Phase 4 complete {status}. Output: {result['output_dir']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Phase 4 failed: {exc}", file=sys.stderr)
        raise
