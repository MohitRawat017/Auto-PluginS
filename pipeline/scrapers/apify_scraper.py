from typing import Any

from apify_client import ApifyClient

DEFAULT_ACTOR_ID = "crawlerbros/figma-community-scraper"


def fetch_plugins_from_apify(
    *,
    apify_token: str,
    actor_id: str | None = None,
    max_plugins: int,
    category: str,
    sort_by: str,
    search_queries: list[str] | None = None,
    resource_type: str = "plugin",
) -> list[dict[str, Any]]:
    """
    Fetch Figma Community plugins through Apify and normalize the actor output
    to the snake_case schema used by the pipeline.
    """
    actor_id = actor_id or DEFAULT_ACTOR_ID
    client = ApifyClient(apify_token)
    queries = [
        query.strip()
        for query in (search_queries or ["figma plugin"])
        if query.strip()
    ]
    if not queries:
        raise ValueError("At least one non-empty Apify search query is required.")

    normalized_resource_type = {
        "plugins": "plugin",
    }.get(resource_type, resource_type)
    normalized_sort = {
        "popular": "all_time",
        "trending": "trending_30d",
    }.get(sort_by, sort_by)

    run_input = {
        "mode": "searchPlugins",
        "searchQuery": " ".join(queries),
        "resourceType": normalized_resource_type,
        "sortBy": normalized_sort,
        "maxItems": max_plugins,
    }

    # call() starts the actor and waits for its terminal status.
    run = client.actor(actor_id).call(run_input=run_input)
    if run is None:
        raise RuntimeError("Apify actor run failed - check your token and actor ID.")

    dataset_id = run.default_dataset_id
    if not dataset_id:
        raise RuntimeError(
            "Apify actor run returned no dataset ID. "
            f"Run status: {run.status}"
        )

    dataset_items = list(
        client.dataset(dataset_id).iterate_items(limit=max_plugins, clean=True)
    )

    # duplicateCount is the actor's recommended proxy for plugin adoption.
    normalized: list[dict[str, Any]] = []
    for item in dataset_items:
        url = str(item.get("url") or item.get("fileUrl") or "")
        resource_kind = str(item.get("type") or "").lower()
        if resource_kind != "plugin" and "/community/plugin/" not in url:
            continue

        name = item.get("name") or item.get("fileName")
        if not name:
            continue

        normalized.append(
            {
                "name": name,
                "description": item.get("description", ""),
                "tagline": item.get("tagline", ""),
                "install_count": (
                    item.get("duplicateCount")
                    or item.get("viewCount")
                    or item.get("installCount")
                    or 0
                ),
                "like_count": item.get("likeCount") or item.get("likesCount") or 0,
                "category": resource_kind or item.get("category") or category,
                "last_updated_at": (
                    item.get("publishedAt")
                    or item.get("scrapedAt")
                    or item.get("lastUpdatedAt")
                ),
                "creator_name": item.get("author") or item.get("creatorName"),
                "editor_types": item.get("editorTypes") or [],
                "url": url,
            }
        )

    if not normalized:
        raise RuntimeError(
            "Apify scraper returned zero plugin items. The actor may have "
            "returned non-plugin resources; verify its output and actor_id."
        )

    return normalized[:max_plugins]
