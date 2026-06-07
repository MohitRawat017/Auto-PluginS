import json
import os
import sqlite3
from typing import Any

from filters.hard_filters import opportunity_rejection_reason


def generate_report(
    *,
    db: Any,
    run_id: str,
    top_n: int,
    min_score: float,
    save_json: bool,
    save_markdown: bool,
    opportunity_filters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    os.makedirs("results", exist_ok=True)

    with db.connect() as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
              name, description, tagline, category,
              creator_name, url, editor_types,
              install_count, like_count,
              trend_score, trend_keyword, trend_status,
              complexity_score, combined_score, score_breakdown,
              opportunity_note, concept_summary, target_user,
              problem_statement, key_features, differentiation_angle,
              filtered_out
            FROM plugin_ideas
            WHERE run_id = ?
              AND complexity_score IS NOT NULL
              AND combined_score >= ?
            ORDER BY combined_score DESC,
                     install_count DESC,
                     like_count DESC,
                     name COLLATE NOCASE ASC
            """,
            (run_id, min_score),
        )
        rows = cur.fetchall()

    top: list[dict[str, Any]] = []
    excluded_count = 0
    for row in rows:
        item = _row_to_item(row)
        if row["filtered_out"] or (
            opportunity_filters
            and opportunity_rejection_reason(item, opportunity_filters)
        ):
            excluded_count += 1
            continue
        item["rank"] = len(top) + 1
        top.append(item)
        if len(top) >= top_n:
            break

    if save_json:
        with open("results/output.json", "w", encoding="utf-8") as output_file:
            json.dump(top, output_file, ensure_ascii=False, indent=2)

    if save_markdown:
        with open("results/report.md", "w", encoding="utf-8") as report_file:
            report_file.write("# Figma Plugin Research Report\n")
            report_file.write(f"Run: {run_id}\n\n")
            report_file.write(f"## Top {len(top)} Plugin Opportunities\n\n")
            report_file.write(
                f"Filtered before Phase 2 handoff: {excluded_count}\n\n"
            )
            if len(top) < top_n:
                report_file.write(
                    f"Only {len(top)} candidates met the configured filters.\n\n"
                )
            for item in top:
                report_file.write(
                    f"### {item['rank']}. {item['name']} - "
                    f"Score: {item['combined_score']:.2f}\n"
                )
                report_file.write(f"Category: {item['category']}\n")
                report_file.write(
                    f"Installs: {item['install_count']:,} | "
                    f"Likes: {item['like_count']:,}\n"
                )
                trend_display = (
                    str(int(item["trend_score"]))
                    if item["trend_score"] is not None
                    else f"unavailable ({item['trend_status']})"
                )
                report_file.write(
                    f"Trend: {trend_display} | "
                    f"Keyword: {item['trend_keyword'] or 'n/a'}\n"
                )
                if item["complexity_score"] is not None:
                    report_file.write(
                        f"Complexity: {item['complexity_score']}/10\n"
                    )
                report_file.write(
                    f"Opportunity: {item['opportunity_note']}\n\n"
                )
                if item["concept_summary"]:
                    report_file.write(
                        f"Concept: {item['concept_summary']}\n"
                    )
                if item["target_user"]:
                    report_file.write(
                        f"Target user: {item['target_user']}\n"
                    )
                if item["problem_statement"]:
                    report_file.write(
                        f"Problem: {item['problem_statement']}\n"
                    )
                if item["key_features"]:
                    report_file.write(
                        "Candidate features: "
                        + "; ".join(item["key_features"])
                        + "\n"
                    )
                if item["differentiation_angle"]:
                    report_file.write(
                        f"Differentiation: {item['differentiation_angle']}\n"
                    )
                report_file.write("\n")

    return top


def _row_to_item(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "rank": 0,
        "name": row["name"],
        "description": row["description"],
        "tagline": row["tagline"] or "",
        "category": row["category"],
        "creator_name": row["creator_name"] or "",
        "url": row["url"] or "",
        "editor_types": json.loads(row["editor_types"] or "[]"),
        "install_count": row["install_count"],
        "like_count": row["like_count"],
        "trend_score": (
            float(row["trend_score"])
            if row["trend_score"] is not None
            else None
        ),
        "trend_keyword": row["trend_keyword"] or "",
        "trend_status": row["trend_status"] or "unknown",
        "complexity_score": (
            int(row["complexity_score"])
            if row["complexity_score"] is not None
            else None
        ),
        "combined_score": (
            float(row["combined_score"])
            if row["combined_score"] is not None
            else 0.0
        ),
        "score_breakdown": json.loads(row["score_breakdown"] or "{}"),
        "opportunity_note": row["opportunity_note"] or "",
        "concept_summary": row["concept_summary"] or row["description"] or "",
        "target_user": row["target_user"] or "",
        "problem_statement": row["problem_statement"] or "",
        "key_features": json.loads(row["key_features"] or "[]"),
        "differentiation_angle": row["differentiation_angle"] or "",
    }
