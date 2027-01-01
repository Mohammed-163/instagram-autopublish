"""Read-only, conservative Phase 8 knowledge summaries for weekly planning.

This module deliberately does not write to Phase 8 tables or alter the learning
pipeline. It exposes only validated, sufficiently supported knowledge as optional
context for the existing weekly planner.
"""
from __future__ import annotations

from collections import Counter
import json
from typing import Any

from sqlalchemy import inspect, text


def _as_mapping(value: Any) -> dict:
    """Normalize JSON values returned by PostgreSQL and SQLite text queries."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def load_phase8_knowledge_summary(
    engine: Any,
    *,
    min_confidence: float = 0.70,
    min_consistency: float = 0.70,
    min_sample_size: int = 5,
    max_patterns: int = 30,
) -> dict:
    """Return a bounded summary of active Phase 8 knowledge; fail closed.

    Confidence is the Phase 8 engine's internal score, not measured predictive
    accuracy. The summary is advisory and must never replace raw Instagram data.
    """
    required_tables = {"knowledge", "knowledge_patterns", "knowledge_evidence"}
    if not all(inspect(engine).has_table(name) for name in required_tables):
        return {"available": False, "reason": "phase8_tables_unavailable", "patterns": []}

    statement = text("""
        SELECT
            k.knowledge_id,
            k.title,
            k.confidence_score,
            k.confidence_sample_size,
            k.confidence_consistency,
            k.knowledge_version,
            p.pattern_type,
            p.signature,
            e.observation_id,
            e.attributes
        FROM knowledge AS k
        JOIN knowledge_patterns AS p ON p.knowledge_id = k.knowledge_id
        JOIN knowledge_evidence AS e ON e.knowledge_id = k.knowledge_id
        WHERE k.status = 'ACTIVE'
          AND k.confidence_score >= :min_confidence
          AND k.confidence_consistency >= :min_consistency
          AND k.confidence_sample_size >= :min_sample_size
        ORDER BY k.confidence_score DESC, k.confidence_sample_size DESC,
                 k.knowledge_id ASC, e.observation_id ASC
        LIMIT 2000
    """)

    grouped: dict[str, dict] = {}
    with engine.connect() as connection:
        rows = connection.execute(statement, {
            "min_confidence": min_confidence,
            "min_consistency": min_consistency,
            "min_sample_size": min_sample_size,
        }).mappings()

        for row in rows:
            item = grouped.setdefault(str(row["knowledge_id"]), {
                "knowledge_id": str(row["knowledge_id"]),
                "title": str(row["title"]),
                "pattern_type": str(row["pattern_type"]),
                "confidence_score": float(row["confidence_score"]),
                "sample_size": int(row["confidence_sample_size"]),
                "consistency": float(row["confidence_consistency"]),
                "knowledge_version": int(row["knowledge_version"]),
                "topic": "",
                "metrics": set(),
                "visual_styles": Counter(),
                "evidence_ids": set(),
            })
            signature = _as_mapping(row["signature"])
            attributes = _as_mapping(row["attributes"])
            metric_name = str(signature.get("metric_name") or "").strip()
            topic = str(attributes.get("topic_slug") or signature.get("subject_id") or "").strip()
            if topic and not item["topic"]:
                item["topic"] = topic
            if metric_name:
                item["metrics"].add(metric_name)
            observation_id = str(row["observation_id"] or "").strip()
            if observation_id:
                item["evidence_ids"].add(observation_id)
            visual_style = str(attributes.get("visual_style") or "").strip()
            if visual_style:
                item["visual_styles"][visual_style] += 1

    patterns = []
    for item in grouped.values():
        # The persisted sample size is the engine's sample count. Evidence rows
        # are separately bounded so incomplete joins cannot inflate support.
        if len(item["evidence_ids"]) < min_sample_size:
            continue
        patterns.append({
            "topic": item["topic"] or item["title"],
            "metrics": sorted(item["metrics"]),
            "pattern_type": item["pattern_type"],
            "confidence_score": round(item["confidence_score"], 4),
            "sample_size": item["sample_size"],
            "consistency": round(item["consistency"], 4),
            "evidence_count": len(item["evidence_ids"]),
            "visual_styles": [
                name for name, _ in item["visual_styles"].most_common(3)
            ],
            "knowledge_version": item["knowledge_version"],
        })

    patterns.sort(
        key=lambda item: (
            -item["confidence_score"],
            -item["sample_size"],
            item["topic"],
            tuple(item["metrics"]),
        )
    )
    return {
        "available": bool(patterns),
        "source": "Phase 8 active knowledge; conservative thresholds applied",
        "thresholds": {
            "min_confidence": min_confidence,
            "min_consistency": min_consistency,
            "min_sample_size": min_sample_size,
        },
        "patterns": patterns[:max_patterns],
        "interpretation": (
            "Confidence is an internal evidence score, not predictive accuracy "
            "or proof of causation. Treat patterns as hypotheses and verify "
            "them against raw Instagram performance."
        ),
    }
