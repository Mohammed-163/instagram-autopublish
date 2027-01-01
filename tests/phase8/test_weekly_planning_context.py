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
