"""One reviewed, date-bounded Quran storyboard; not part of the opener test."""
from datetime import date
from .quran_content import format_verse_reference, verse_by_key

STORYBEAT_DAY = date(2026, 12, 3)  # Baghdad local
STORYBEAT_SLOT = 1
STORYBEAT_STYLE = "heldout_quran_storybeat_v1"
STORYBEAT_FALLBACK_STYLE = "heldout_quran_storybeat_static_v1"
AYAH_KEY = "94:5-6"
HOOK = "ردّيت «آني بخير»، بس يومك كان ثگيل؟"
REFLECTION = "إذا اليوم ثگيل عليك، آني يمّك. مو لازم تعدّيه وحدك."


def eligible_slot(day: date, slot: int, enabled: str | None) -> bool:
    return (enabled or "").strip().lower() == "true" and (day, slot) == (STORYBEAT_DAY, STORYBEAT_SLOT)


def allowed_with_plan(planned_ayah_keys: set[str], previously_used: set[str]) -> bool:
    # Don't let a pilot block or duplicate any other planned verse.
    return AYAH_KEY not in planned_ayah_keys and AYAH_KEY not in previously_used


def editorial_content() -> tuple[dict, dict]:
    verse = verse_by_key(AYAH_KEY)
    content = {
        "topic_slug": "heldout-not-alone-when-day-heavy",
        "hook_line": HOOK,
        "fact_line": REFLECTION,
        "cta_line": "وقفة قصيرة",
        "pixabay_query": "quiet evening warm window",
        "caption_arabic": (
            f"{HOOK}\n\n"
            f"﴿{verse['text']}﴾\n"
            f"({format_verse_reference(verse)})\n{verse['source']}\n\n"
            f"وقفة: {REFLECTION}"
        ),
        "hashtags": ["#آية_وطمأنينة", "#تدبر"],
    }
    return verse, content
