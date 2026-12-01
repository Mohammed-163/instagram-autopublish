from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from phase5_6.lib.sheets_client import SheetsClient
from phase5_6.lib.storybeat_pilot import (
    AYAH_KEY, STORYBEAT_DAY, STORYBEAT_FALLBACK_STYLE, STORYBEAT_STYLE,
    allowed_with_plan, editorial_content, eligible_slot,
)
from phase5_6.scripts import daily_generate


def test_single_heldout_slot_and_licensed_reference():
    assert eligible_slot(STORYBEAT_DAY, 1, "true")
    assert not eligible_slot(STORYBEAT_DAY, 1, "false")
    assert not eligible_slot(STORYBEAT_DAY, 1, None)
    assert not eligible_slot(STORYBEAT_DAY, 2, "true")
    assert not eligible_slot(STORYBEAT_DAY + timedelta(days=1), 1, "true")
    assert not allowed_with_plan({AYAH_KEY}, set())
    assert not allowed_with_plan(set(), {AYAH_KEY})
    verse, content = editorial_content()
    assert verse["key"] == "94:5-6"
    assert content["caption_arabic"].count(verse["text"]) == 1
    assert "الآيات من 5 إلى 6" in content["caption_arabic"]
    assert "https://quran.com/94/5-6" in content["caption_arabic"]
    assert "مو لازم تعدّيه وحدك" in content["fact_line"]


def test_nonmutating_weekly_plan_guard_rejects_incomplete_or_bad_rows():
    start = STORYBEAT_DAY - timedelta(days=4)
    records = [{"date": (start + timedelta(days=i)).isoformat(),
                "post_count": 1, "post_1_ayah_key": f"2:{i+1}"} for i in range(7)]
    ws = Mock()
    ws.get_all_records.return_value = records
    sheets = object.__new__(SheetsClient)
    sheets._ws = Mock(return_value=ws)
    assert sheets.read_weekly_planned_ayah_keys(start.isoformat()) == {f"2:{i+1}" for i in range(7)}
    ws.get_all_records.return_value = records[:-1]
    with pytest.raises(ValueError, match="Incomplete"):
        sheets.read_weekly_planned_ayah_keys(start.isoformat())
    ws.get_all_records.return_value = records + records[:1]
    with pytest.raises(ValueError, match="Duplicate"):
        sheets.read_weekly_planned_ayah_keys(start.isoformat())
    assert [call[0] for call in ws.method_calls] == ["get_all_records"] * 3


@pytest.fixture
def services(monkeypatch):
    monkeypatch.setenv("CREATIVE_STORYBEAT_ENABLED", "true")
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.setattr("sys.argv", ["daily_generate"])
    monkeypatch.setattr(daily_generate, "_check_required_env_vars", Mock())
    monkeypatch.setattr(daily_generate, "_require_env", Mock(return_value="test"))
    monkeypatch.setattr(daily_generate, "_load_json_secret", Mock(return_value="test"))
    monkeypatch.setattr(daily_generate, "TelegramNotifier", Mock())
    monkeypatch.setattr(daily_generate, "PixabayClient", Mock())
    monkeypatch.setattr(daily_generate, "_fetch_vetted_background", Mock(return_value="bg.png"))
    monkeypatch.setattr(daily_generate, "_get_today_theme_from_weekly_plan", Mock(return_value=(None, None)))
    monkeypatch.setattr(daily_generate, "today_baghdad", Mock(return_value=datetime(2026, 12, 3, 5)))
    history = {"post_indexes": set(), "explanations": [], "ayah_keys": set()}
    sheets = Mock()
    sheets.is_paused.return_value = False
    sheets.get_today_plan.return_value = {
        "post_count": 2, "post_1_time": "13:00", "post_1_topic": "دعاء", "post_1_ayah_key": "2:45",
        "post_2_time": "18:00", "post_2_topic": "شكراً", "post_2_ayah_key": "2:152",
    }
    sheets.read_weekly_planned_ayah_keys.return_value = {"2:45", "2:152"}
    sheets.get_weekly_content_history.return_value = history
    monkeypatch.setattr(daily_generate, "SheetsClient", Mock(return_value=sheets))
    renderer = Mock()
    renderer.build_storybeat_video.return_value = ("storybeat.mp4", "normal.mp3")
    renderer.build_post_video.return_value = ("quran.mp4", "normal.mp3")
    monkeypatch.setattr(daily_generate, "VideoCreator", Mock(return_value=renderer))
    model = Mock()
    model.generate_hope_post_content.side_effect = lambda topic,*args,**kwargs: {
        "topic_slug": "quran-test", "hook_line": "كلام ثاني هادي اليوم وظريف",
        "iraqi_explanation": "وقفة ثانية لا تشبه كلام الدعاء" if topic == "دعاء" else "احمد الله على ما وهبك بالخير دائماً",
        "cta_line": "تابع للمزيد", "pixabay_query": "soft dusk sky",
        "caption_arabic": "كلام هادي", "hashtags": "#وقفة",
    }
    model.rewrite_situation_hook.return_value = "شي مختلف ثاني هادي اليوم"
    monkeypatch.setattr(daily_generate, "GeminiClient", Mock(return_value=model))
    drive = Mock()
    drive.upload_video.side_effect = ["first-test-id", "second-test-id"]
    monkeypatch.setattr(daily_generate, "DriveClient", Mock(return_value=drive))
    return sheets, model, renderer, drive, history


@pytest.mark.parametrize("use_static", [False, True])
def test_replaces_exact_slot_without_duplicate_rerun(services, use_static):
    sheets, model, renderer, drive, history = services
    if use_static:
        renderer.build_storybeat_video.side_effect = RuntimeError("simulated encoder error")
    daily_generate.main()
    rows = [call.args[0] for call in sheets.append_daily_log.call_args_list]
    assert len(rows) == 2
    assert rows[0]["post_index"] == 1 and rows[0]["scheduled_time"] == "2026-12-03T10:00:00"
    assert rows[1]["post_index"] == 2 and rows[1]["scheduled_time"] == "2026-12-03T15:00:00"
    assert rows[0]["visual_style"] == (STORYBEAT_FALLBACK_STYLE if use_static else STORYBEAT_STYLE)
    assert rows[0]["ayah_key"] == AYAH_KEY and rows[1]["ayah_key"] == "2:152"
    assert rows[0]["music_file"] == rows[1]["music_file"] == "normal.mp3"
    assert model.generate_hope_post_content.call_count == 1
    assert renderer.build_storybeat_video.call_count == 1
    assert renderer.build_post_video.call_count == (2 if use_static else 1)
    daily_generate.main()
    assert sheets.read_weekly_planned_ayah_keys.call_count == 1
    assert sheets.append_daily_log.call_count == drive.upload_video.call_count == 2


@pytest.mark.parametrize("blocked", ["conflict", "read_failure", "off"])
def test_uncertain_or_disabled_plan_runs_unchanged(services, monkeypatch, blocked):
    sheets, model, renderer, drive, history = services
    if blocked == "conflict":
        sheets.read_weekly_planned_ayah_keys.return_value = {AYAH_KEY}
    elif blocked == "read_failure":
        sheets.read_weekly_planned_ayah_keys.side_effect = ValueError("unverified")
    else:
        monkeypatch.delenv("CREATIVE_STORYBEAT_ENABLED")
    daily_generate.main()
    rows = [call.args[0] for call in sheets.append_daily_log.call_args_list]
    assert [row["ayah_key"] for row in rows] == ["2:45", "2:152"]
    renderer.build_storybeat_video.assert_not_called()
    assert all("__opener_" in row["visual_style"] for row in rows)
