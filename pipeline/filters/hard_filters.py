import re
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text or ""))


def apply_hard_filters(
    ideas: list[dict[str, Any]],
    config: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    survivors: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []

    max_install_count = int(config.get("max_install_count", 500000))
    max_complexity_score = int(config.get("max_complexity_score", 7))
    min_description_words = int(config.get("min_description_words", 20))
    max_months_since_update = config.get("max_months_since_update")
    reject_keywords = [
        str(keyword).lower()
        for keyword in config.get("reject_keywords", [])
        if str(keyword).strip()
    ]

    for idea in ideas:
        decision = _rejection_for_idea(
            idea=idea,
            max_install_count=max_install_count,
            max_complexity_score=max_complexity_score,
            min_description_words=min_description_words,
            max_months_since_update=max_months_since_update,
            reject_keywords=reject_keywords,
        )
        if decision is None:
            survivors.append(idea)
            decisions.append(
                {
                    "stage": "hard_filter",
                    "idea": idea.get("name", ""),
                    "decision": "accepted",
                    "timestamp": utc_now(),
                }
            )
            continue

        decisions.append(
            {
                "stage": "hard_filter",
                "idea": idea.get("name", ""),
                "decision": "rejected",
                "reason": decision["reason"],
                "value": decision["value"],
                "threshold": decision["threshold"],
                "timestamp": utc_now(),
            }
        )

    return survivors, decisions


def opportunity_rejection_reason(
    idea: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any] | None:
    reject_keywords = [
        str(keyword).lower()
        for keyword in config.get("reject_keywords", [])
        if str(keyword).strip()
    ]
    return _rejection_for_idea(
        idea=idea,
        max_install_count=int(config.get("max_install_count", 500000)),
        max_complexity_score=int(config.get("max_complexity_score", 7)),
        min_description_words=int(config.get("min_description_words", 20)),
        max_months_since_update=config.get("max_months_since_update"),
        reject_keywords=reject_keywords,
    )


def _rejection_for_idea(
    *,
    idea: dict[str, Any],
    max_install_count: int,
    max_complexity_score: int,
    min_description_words: int,
    max_months_since_update: int | None,
    reject_keywords: list[str],
) -> dict[str, Any] | None:
    install_count = int(idea.get("install_count") or 0)
    if install_count > max_install_count:
        return {
            "reason": "market_leader",
            "value": install_count,
            "threshold": max_install_count,
        }

    complexity_score = idea.get("complexity_score")
    if complexity_score is not None and int(complexity_score) > max_complexity_score:
        return {
            "reason": "too_complex",
            "value": int(complexity_score),
            "threshold": max_complexity_score,
        }

    if max_months_since_update is not None:
        raw_date = idea.get("last_updated_at")
        if raw_date:
            try:
                updated = datetime.fromisoformat(str(raw_date).rstrip("Z"))
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=timezone.utc)
                months_ago = (datetime.now(timezone.utc) - updated).days / 30.44
                if months_ago > int(max_months_since_update):
                    return {
                        "reason": "actively_maintained",
                        "value": round(months_ago, 1),
                        "threshold": max_months_since_update,
                    }
            except (ValueError, TypeError):
                pass

    description_words = _word_count(str(idea.get("description") or ""))
    if description_words < min_description_words:
        return {
            "reason": "insufficient_signal",
            "value": description_words,
            "threshold": min_description_words,
        }

    note = str(idea.get("opportunity_note") or "").lower()
    for keyword in reject_keywords:
        if keyword in note:
            return {
                "reason": "opportunity_note_flagged",
                "value": keyword,
                "threshold": "not present",
            }

    return None
