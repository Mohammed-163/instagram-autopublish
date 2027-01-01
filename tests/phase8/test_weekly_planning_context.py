from __future__ import annotations

from sqlalchemy import create_engine

from phase5_6.lib.phase8_knowledge import load_phase8_knowledge_summary
from phase8_learning.database.models import Base


def test_missing_phase8_tables_fail_closed() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        result = load_phase8_knowledge_summary(engine)
        assert result["available"] is False
        assert result["patterns"] == []
    finally:
        engine.dispose()


def test_empty_phase8_schema_returns_no_patterns() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        result = load_phase8_knowledge_summary(engine)
        assert result["available"] is False
        assert result["patterns"] == []
        assert result["source"].startswith("Phase 8")
    finally:
        engine.dispose()


def test_supported_active_knowledge_is_summarized() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(Base.metadata.tables["knowledge"].insert().values(
                knowledge_id="knowledge-1",
                title="Pattern:saves:hope",
                status="ACTIVE",
                fingerprint_hash="f" * 64,
                structural_fingerprint="s" * 64,
                feature_fingerprint="x" * 64,
                knowledge_version=2,
                fingerprint_version="1.0.0",
                engine_version="1.0.0",
                schema_version="1.0.0",
                confidence_score=0.91,
                confidence_sample_size=6,
                confidence_consistency=0.88,
                confidence_components={},
                explainability={},
                previous_knowledge_id=None,
            ))
            connection.execute(Base.metadata.tables["knowledge_patterns"].insert().values(
                knowledge_id="knowledge-1",
                pattern_type="BEHAVIORAL",
                description="Repeated saves pattern",
                signature={"subject_id": "hope", "metric_name": "saved"},
            ))
            connection.execute(Base.metadata.tables["knowledge_evidence"].insert(), [
                {
                    "knowledge_id": "knowledge-1",
                    "observation_id": f"obs-{index}",
                    "strength": "STRONG",
                    "attributes": {"topic_slug": "hope", "visual_style": "minimal"},
                }
                for index in range(6)
            ])

        result = load_phase8_knowledge_summary(engine)
        assert result["available"] is True
        assert len(result["patterns"]) == 1
        pattern = result["patterns"][0]
        assert pattern["topic"] == "hope"
        assert pattern["metrics"] == ["saved"]
        assert pattern["evidence_count"] == 6
        assert pattern["confidence_score"] == 0.91
    finally:
        engine.dispose()
