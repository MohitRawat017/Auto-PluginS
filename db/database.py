import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from filters.hard_filters import opportunity_rejection_reason


@dataclass
class Database:
    db_path: str

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def ensure_schema(self) -> None:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS plugin_ideas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT,
                    name TEXT,
                    description TEXT,
                    tagline TEXT,
                    category TEXT,
                    creator_name TEXT,
                    url TEXT,
                    editor_types TEXT,
                    install_count INTEGER,
                    like_count INTEGER,
                    trend_score REAL,
                    trend_keyword TEXT,
                    trend_status TEXT,
                    complexity_score INTEGER,
                    combined_score REAL,
                    score_breakdown TEXT,
                    opportunity_note TEXT,
                    concept_summary TEXT,
                    target_user TEXT,
                    problem_statement TEXT,
                    key_features TEXT,
                    differentiation_angle TEXT,
                    filtered_out BOOLEAN,
                    created_at TEXT
                )
                """
            )
            required_columns = {
                "tagline": "TEXT",
                "creator_name": "TEXT",
                "url": "TEXT",
                "editor_types": "TEXT",
                "trend_keyword": "TEXT",
                "trend_status": "TEXT",
                "score_breakdown": "TEXT",
                "concept_summary": "TEXT",
                "target_user": "TEXT",
                "problem_statement": "TEXT",
                "key_features": "TEXT",
                "differentiation_angle": "TEXT",
            }
            existing_columns = {
                row[1] for row in cur.execute("PRAGMA table_info(plugin_ideas)")
            }
            for column_name, column_type in required_columns.items():
                if column_name not in existing_columns:
                    cur.execute(
                        f"ALTER TABLE plugin_ideas "
                        f"ADD COLUMN {column_name} {column_type}"
                    )
            conn.commit()

    @staticmethod
    def _resolve_weights(
        weights: dict[str, Any],
        trends_available: bool,
    ) -> tuple[float, float, float]:
        """Return (w_installs, w_likes, w_trend) redistributing trend weight when unavailable."""
        w_installs = float(weights.get("installs", 0.40))
        w_likes = float(weights.get("likes", 0.30))
        w_trend = float(weights.get("trend_score", 0.30))
        if not trends_available:
            available_weight = w_installs + w_likes
            if available_weight <= 0:
                raise ValueError("Install and like weights cannot both be zero.")
            w_installs /= available_weight
            w_likes /= available_weight
            w_trend = 0.0
        return w_installs, w_likes, w_trend

    @staticmethod
    def _normalize_to_unit(value: float, min_value: float, max_value: float) -> float:
        if max_value == min_value:
            return 0.0
        v = (value - min_value) / (max_value - min_value)
        if v < 0.0:
            return 0.0
        if v > 1.0:
            return 1.0
        return v

    def _compute_combined_scores_for_run(self, cur, run_id: str, weights: dict[str, Any]) -> None:
        # Fetch all rows for this run to compute dataset-relative normalization.
        cur.execute(
            """
            SELECT id, install_count, like_count, trend_score, trend_status
            FROM plugin_ideas
            WHERE run_id = ?
            """,
            (run_id,),
        )
        rows = cur.fetchall()

        if not rows:
            return

        max_installs = max((r[1] or 0) for r in rows)
        max_likes = max((r[2] or 0) for r in rows)

        trends_available = any(
            row[4] == "ok" and row[3] is not None for row in rows
        )
        w_installs, w_likes, w_trend = self._resolve_weights(weights, trends_available)

        for row_id, install_count, like_count, trend_score, trend_status in rows:
            install_unit = self._normalize_to_unit(float(install_count or 0), 0.0, float(max_installs or 0))
            like_unit = self._normalize_to_unit(float(like_count or 0), 0.0, float(max_likes or 0))
            trend_unit = (
                float(trend_score) / 100.0
                if trend_status == "ok" and trend_score is not None
                else 0.5
            )

            combined_score = install_unit * w_installs + like_unit * w_likes + trend_unit * w_trend
            breakdown = {
                "adoption": {
                    "raw": int(install_count or 0),
                    "normalized": round(install_unit, 6),
                    "weight": round(w_installs, 6),
                    "contribution": round(install_unit * w_installs, 6),
                },
                "likes": {
                    "raw": int(like_count or 0),
                    "normalized": round(like_unit, 6),
                    "weight": round(w_likes, 6),
                    "contribution": round(like_unit * w_likes, 6),
                },
                "trend": {
                    "raw": trend_score,
                    "status": trend_status or "unknown",
                    "normalized": round(trend_unit, 6) if w_trend else None,
                    "weight": round(w_trend, 6),
                    "contribution": round(trend_unit * w_trend, 6),
                },
            }
            cur.execute(
                """
                UPDATE plugin_ideas
                SET combined_score = ?, score_breakdown = ?
                WHERE id = ?
                """,
                (combined_score, json.dumps(breakdown), row_id),
            )

    def insert_plugins(self, *, run_id: str, plugins: list[dict[str, Any]]) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")

        with self.connect() as conn:
            cur = conn.cursor()
            for p in plugins:
                cur.execute(
                    """
                    INSERT INTO plugin_ideas (
                        run_id, name, description, tagline, category,
                        creator_name, url, editor_types,
                        install_count, like_count,
                        trend_score, trend_keyword, trend_status,
                        complexity_score, combined_score, score_breakdown,
                        opportunity_note, concept_summary, target_user,
                        problem_statement, key_features, differentiation_angle,
                        filtered_out, created_at
                    )
                    VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        run_id,
                        p.get("name"),
                        p.get("description"),
                        p.get("tagline"),
                        p.get("category"),
                        p.get("creator_name"),
                        p.get("url"),
                        json.dumps(p.get("editor_types") or []),
                        p.get("install_count"),
                        p.get("like_count"),
                        p.get("trend_score"),
                        p.get("trend_keyword"),
                        p.get("trend_status"),
                        p.get("complexity_score"),
                        p.get("combined_score"),
                        json.dumps(p.get("score_breakdown") or {}),
                        p.get("opportunity_note"),
                        p.get("concept_summary"),
                        p.get("target_user"),
                        p.get("problem_statement"),
                        json.dumps(p.get("key_features") or []),
                        p.get("differentiation_angle"),
                        p.get("filtered_out"),
                        now,
                    ),
                )
            conn.commit()

    def score_and_persist_with_groq(
        self,
        *,
        groq_api_key: str,
        plugins: list[dict[str, Any]],
        run_id: str,
        complexity_threshold: int,
        weights: dict[str, Any],
        model: str = "openai/gpt-oss-20b",
        max_llm_candidates: int = 20,
        max_output_tokens: int = 500,
        reuse_previous_analysis: bool = True,
        opportunity_filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Runs Groq scoring for complexity + opportunity_note; persists to DB.
        Also recomputes combined_score using dataset-relative normalization.
        """
        # Insert base rows first (combined_score provisional already computed in run.py).
        for p in plugins:
            p.setdefault("complexity_score", None)
            p.setdefault("opportunity_note", None)
            p.setdefault("concept_summary", None)
            p.setdefault("target_user", None)
            p.setdefault("problem_statement", None)
            p.setdefault("key_features", [])
            p.setdefault("differentiation_angle", None)
            p.setdefault("filtered_out", False)

        max_installs = max((int(p.get("install_count") or 0) for p in plugins), default=0)
        max_likes = max((int(p.get("like_count") or 0) for p in plugins), default=0)
        trends_available = any(
            p.get("trend_status") == "ok" and p.get("trend_score") is not None
            for p in plugins
        )
        w_installs, w_likes, w_trend = self._resolve_weights(weights, trends_available)

        def priority_score(plugin: dict[str, Any]) -> float:
            install_unit = self._normalize_to_unit(
                float(plugin.get("install_count") or 0),
                0.0,
                float(max_installs or 0),
            )
            like_unit = self._normalize_to_unit(
                float(plugin.get("like_count") or 0),
                0.0,
                float(max_likes or 0),
            )
            trend_unit = (
                float(plugin.get("trend_score") or 0) / 100.0
                if plugin.get("trend_status") == "ok"
                and plugin.get("trend_score") is not None
                else 0.5
            )
            return (
                install_unit * w_installs
                + like_unit * w_likes
                + trend_unit * w_trend
            )

        eligible_plugins = [
            plugin
            for plugin in plugins
            if not opportunity_filters
            or opportunity_rejection_reason(plugin, opportunity_filters) is None
        ]
        candidates = sorted(
            eligible_plugins,
            key=lambda p: (
                -priority_score(p),
                -(int(p.get("install_count") or 0)),
                -(int(p.get("like_count") or 0)),
                str(p.get("name") or "").lower(),
            ),
        )[: max(0, max_llm_candidates)]

        self.insert_plugins(run_id=run_id, plugins=plugins)

        to_score = []
        for plugin in candidates:
            if reuse_previous_analysis and self._reuse_previous_analysis(
                run_id=run_id,
                plugin=plugin,
            ):
                continue
            to_score.append(plugin)

        system_prompt = (
            "You are producing a grounded competitive-research brief for a Figma plugin.\n"
            "Return ONLY valid JSON with keys: complexity_score (integer 1-10), "
            "opportunity_note (string), concept_summary (2-4 sentences), "
            "target_user (string), problem_statement (string), "
            "key_features (array of 3-6 short strings), and "
            "differentiation_angle (string).\n"
            "Use only the supplied marketplace evidence. The opportunity note and "
            "differentiation angle should identify a plausible gap, not recommend "
            "copying the existing plugin. Clearly label uncertainty when evidence "
            "is thin.\n"
            "Rules: score higher for real-time sync with external services, OAuth/auth, video/audio processing, "
            "AI image generation. Score lower for simple UI overlays, text tools, export helpers, color tools.\n"
        )

        if to_score:
            from groq import Groq  # dependency verification at runtime

            client = Groq(api_key=groq_api_key)

        for plugin in to_score:
            name = plugin.get("name", "")
            description = plugin.get("description", "")
            tagline = plugin.get("tagline", "")

            user_prompt = (
                f"Plugin name: {name}\n"
                f"Tagline: {tagline}\n"
                f"Marketplace description: {description}\n"
                f"Adoption proxy: {plugin.get('install_count', 0)}\n"
                f"Likes: {plugin.get('like_count', 0)}"
            )

            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=max_output_tokens,
            )

            content = resp.choices[0].message.content
            parsed = json.loads(content)

            complexity_score = int(parsed["complexity_score"])
            opportunity_note = str(parsed["opportunity_note"])
            concept_summary = str(parsed.get("concept_summary") or description)
            target_user = str(parsed.get("target_user") or "Figma users")
            problem_statement = str(
                parsed.get("problem_statement")
                or "Insufficient source evidence to define the problem."
            )
            key_features = [
                str(feature)
                for feature in parsed.get("key_features", [])
                if str(feature).strip()
            ][:6]
            differentiation_angle = str(
                parsed.get("differentiation_angle")
                or "Requires further competitive validation."
            )

            filtered_out = complexity_score > complexity_threshold

            with self.connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE plugin_ideas
                    SET complexity_score = ?,
                        opportunity_note = ?,
                        concept_summary = ?,
                        target_user = ?,
                        problem_statement = ?,
                        key_features = ?,
                        differentiation_angle = ?,
                        filtered_out = ?
                    WHERE run_id = ? AND name = ? AND description = ?
                    """,
                    (
                        complexity_score,
                        opportunity_note,
                        concept_summary,
                        target_user,
                        problem_statement,
                        json.dumps(key_features),
                        differentiation_angle,
                        1 if filtered_out else 0,
                        run_id,
                        name,
                        description,
                    ),
                )
                conn.commit()

        # Recompute combined_score using dataset-relative normalization per plan.
        with self.connect() as conn:
            cur = conn.cursor()
            self._compute_combined_scores_for_run(cur, run_id, weights)
            conn.commit()

        return plugins

    def _reuse_previous_analysis(self, *, run_id: str, plugin: dict[str, Any]) -> bool:
        name = plugin.get("name")
        description = plugin.get("description")
        url = plugin.get("url")

        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT complexity_score, opportunity_note, concept_summary,
                       target_user, problem_statement, key_features,
                       differentiation_angle, filtered_out
                FROM plugin_ideas
                WHERE run_id != ?
                  AND complexity_score IS NOT NULL
                  AND (
                    (url IS NOT NULL AND url != '' AND url = ?)
                    OR (name = ? AND description = ?)
                  )
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (run_id, url, name, description),
            )
            previous = cur.fetchone()
            if previous is None:
                return False

            cur.execute(
                """
                UPDATE plugin_ideas
                SET complexity_score = ?,
                    opportunity_note = ?,
                    concept_summary = ?,
                    target_user = ?,
                    problem_statement = ?,
                    key_features = ?,
                    differentiation_angle = ?,
                    filtered_out = ?
                WHERE run_id = ? AND name = ? AND description = ?
                """,
                (
                    previous[0],
                    previous[1],
                    previous[2],
                    previous[3],
                    previous[4],
                    previous[5],
                    previous[6],
                    previous[7],
                    run_id,
                    name,
                    description,
                ),
            )
            conn.commit()
            return True
