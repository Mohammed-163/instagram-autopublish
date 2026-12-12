from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

from phase5_6.lib.calendar_motion import (
    COVER_MS, LEGACY_COVER_MS, PILOT_DATE, STYLE, Motion, calendar_status, pilot_slot, thumbnail_offset,
)
from phase5_6.lib.instagram_client import InstagramClient
from phase5_6.scripts.fetch_insights import due_milestones


def test_slot_routing_and_covers_are_date_scoped():
    assert pilot_slot(PILOT_DATE, 1, 2)
    assert not pilot_slot(PILOT_DATE, 2, 2)
    assert not pilot_slot(PILOT_DATE, 1, 1)
    assert not pilot_slot("2026-12-14", 1, 2)
    assert thumbnail_offset({"date": PILOT_DATE, "post_index": 1, "visual_style": STYLE}) == COVER_MS
    assert thumbnail_offset({"date": PILOT_DATE, "post_index": "2"}) == LEGACY_COVER_MS
    assert thumbnail_offset({"date": "2026-12-14", "post_index": 1, "visual_style": STYLE}) is None


def test_calendar_requires_all_distinct_real_media_and_baghdad_day():
    plans = [{"date": f"2026-12-{day:02}", "post_count": 2 if day in (8,10) else 1}
             for day in (8,9,10,11,13)]
    def post(day, slot, media, status="published", at=None):
        return {"date": f"2026-12-{day:02}", "post_index": slot, "media_id": media,
                "status": status, "published_at": at or f"2026-12-{day:02}T14:15:00"}
    rows = [
        post(8, 1, "123", "cleaned"), post(8, 2, "456"), post(9, 1, "789"),
        post(10, 1, "012"), post(10, 2, "012"), post(11, 1, "345", "hold"),
        post(13, 1, "654", at="2026-12-13T22:00:00"),
    ]
    assert calendar_status(date(2026,12,13), plans, rows) == ({8,9}, {8,10})


def test_reels_thumbnail_parameter_is_sent_only_when_supplied():
    for mode in ("instagram", "facebook"):
        client = object.__new__(InstagramClient)
        client.ig_business_id = "123"
        client.mode = mode
        client._request = Mock(return_value={"id": "456"})
        assert client.create_reel_container("https://example.org/a.mp4", "caption", thumb_offset_ms=COVER_MS) == "456"
        assert client._request.call_args.args == ("POST", "123/media")
        assert client._request.call_args.kwargs["params"]["thumb_offset"] == "8000"
        client.create_reel_container("https://example.org/a.mp4", "caption")
        assert "thumb_offset" not in client._request.call_args.kwargs["params"]


def test_hourly_milestones_cover_both_pilot_slots_only():
    pub = datetime(2026, 12, 13, 10, 1, tzinfo=timezone.utc)
    for i in (1, 2):
        row = {"date": PILOT_DATE, "post_index": i}
        for h in range(1, 25):
            target = pub + timedelta(hours=h)
            assert due_milestones(row, pub, target + timedelta(minutes=14)) == [(f"{h}h", target)]
        assert not due_milestones(row, pub, pub+timedelta(hours=25))
    assert not due_milestones({"date":"2026-12-14","post_index":1},pub,pub+timedelta(hours=3))


def test_cover_at_eight_seconds_is_full_static_verse_card():
    scene = Motion(date(2026,12,13), {8,9}, {8,10},
                   "مَا وَدَّعَكَ رَبُّكَ وَمَا قَلَىٰ", "الضحى، الآية 3",
                   "من يطول التعب تحس إنك وحدك؟", "خذها خطوة خطوة، واتّكل على الله.")
    assert scene.frame(COVER_MS/1000).tobytes() == scene.verse.tobytes()
    assert scene.frame(1).tobytes() != scene.verse.tobytes()


def test_gemini_copy_and_analysis_run_independent_models():
    from phase5_6.lib.gemini_client import GeminiClient
    copy = GeminiClient(["not-a-real-key"])
    analysis = GeminiClient(["not-a-real-key"], analysis=True)
    assert copy._preferred_model == "gemini-4-hydrogen"
    assert "gemini-3.8-flash" in copy._engine.models
    assert not any(m in copy._engine.models for m in ("gemini-4-carbon","gemini-4-neon"))
    assert analysis._preferred_model == "gemini-3.5-flash-lite"
    assert "gemini-4-hydrogen" not in analysis._engine.models
    for client in (copy, analysis):
        client._engine.generate = Mock(return_value='{}')
        assert client._call_with_fallback("test") == "{}"
        client._engine.generate.assert_called_once_with("test", preferred_model=client._preferred_model)
