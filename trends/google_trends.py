from __future__ import annotations

import math
from typing import Any

from pytrends.exceptions import TooManyRequestsError
from pytrends.request import TrendReq


def _extract_core_keyword(plugin: dict[str, Any]) -> str:
    name = str(plugin.get("name") or "").strip()
    source = name or "plugin"
    words = [
        word.strip(".,:;!?()[]{}").lower()
        for word in source.replace("/", " ").replace("-", " ").split()
        if word.strip(".,:;!?()[]{}")
    ]
    core_words = [word for word in words if word not in {"plugin", "figma"}]
    core = " ".join(core_words[:4]) or "plugin"
    return f"figma {core}"


def _score_momentum_series(series: Any) -> int | None:
    """
    Compare the latest four observations with the preceding four.

    A flat series scores 50, rising interest scores above 50, and declining
    interest scores below 50. Google Trends values are relative, so this is a
    momentum score rather than search volume.
    """
    try:
        values = [float(value) for value in series.dropna().tolist()]
    except (AttributeError, TypeError, ValueError):
        return None

    if len(values) < 8 or max(values, default=0.0) <= 0:
        return None

    previous = sum(values[-8:-4]) / 4
    recent = sum(values[-4:]) / 4
    if previous <= 0:
        return 100 if recent > 0 else None

    relative_change = (recent - previous) / previous
    return round(max(0.0, min(100.0, 50.0 + 50.0 * math.tanh(relative_change))))


def get_trend_scores_for_plugins(
    plugins: list[dict[str, Any]],
    *,
    geo: str = "US",
    timeframe: str = "today 3-m",
    batch_size: int = 5,
) -> list[dict[str, Any]]:
    """
    Enrich plugins with trend_score, trend_keyword, and trend_status.

    pytrends uses undocumented Google endpoints and may be rate-limited. Missing
    data is represented as None and never disguised as a neutral score.
    """
    if not plugins:
        return plugins

    for plugin in plugins:
        plugin["trend_keyword"] = _extract_core_keyword(plugin)
        plugin["trend_score"] = None
        plugin["trend_status"] = "pending"

    pytrends = TrendReq(hl="en-US", tz=0)
    rate_limited = False

    for start in range(0, len(plugins), batch_size):
        batch = plugins[start : start + batch_size]
        keywords = list(dict.fromkeys(plugin["trend_keyword"] for plugin in batch))

        if rate_limited:
            for plugin in batch:
                plugin["trend_status"] = "rate_limited"
            continue

        try:
            pytrends.build_payload(keywords, timeframe=timeframe, geo=geo)
            interest = pytrends.interest_over_time()
        except TooManyRequestsError:
            rate_limited = True
            for plugin in batch:
                plugin["trend_status"] = "rate_limited"
            continue
        except Exception as exc:
            status = f"error:{type(exc).__name__}"
            for plugin in batch:
                plugin["trend_status"] = status
            continue

        for plugin in batch:
            keyword = plugin["trend_keyword"]
            if interest is None or getattr(interest, "empty", True):
                plugin["trend_status"] = "no_data"
                continue
            if keyword not in interest.columns:
                plugin["trend_status"] = "no_data"
                continue

            score = _score_momentum_series(interest[keyword])
            plugin["trend_score"] = score
            plugin["trend_status"] = "ok" if score is not None else "no_data"

    return plugins
