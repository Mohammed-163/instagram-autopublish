"""
Daily generation workflow — runs at 05:00 Baghdad time.
Reads today's plan, generates N posts (content + video), uploads to Drive,
logs to Daily_Log with status=ready.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime

import pytz

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import config
from lib.calendar_motion import STYLE as CALENDAR_STYLE, pilot_slot as calendar_slot, render_motion
from lib.curated_hadith import HADITH_STYLE, selected_curated_hadith
from lib.error_handler import handle_unexpected, CriticalError, RecoverableError
from lib.gemini_client import GeminiClient, AllKeysExhaustedError, ImageVettingError
from lib.pixabay_client import PixabayClient
from lib.video_creator import VideoCreator
from lib.drive_client import DriveClient
from lib.sheets_client import SheetsClient
from lib.storybeat_pilot import (
    STORYBEAT_STYLE, STORYBEAT_FALLBACK_STYLE, allowed_with_plan,
    editorial_content as storybeat_content, eligible_slot as storybeat_slot,
)
from lib.telegram_notifier import TelegramNotifier
from lib.hook_experiment import FALLBACK, SITUATION, experiment_style, planned_hook_variant
from lib.quran_content import (
    explanation_is_duplicate, format_verse_reference, sunday_of, verse_by_key,
    verse_reference_parts,
)

REQUIRED_VARS = [
    "GOOGLE_SHEET_ID", "GOOGLE_DRIVE_FOLDER_ID",
    "GEMINI_API_KEY_1", "GEMINI_API_KEY_IMAGE_CHECK", "PIXABAY_API_KEY",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
]


def _prepare_caption_and_hashtags(caption: str, hashtags, verse: dict) -> tuple[str, list[str]]:
    """Remove model placeholders/duplicate verse text and return unique hashtags."""
    caption = str(caption or "")
    ayah_text = str(verse.get("text", "")).strip()
    surah, first_ayah, last_ayah = verse_reference_parts(verse)

    # The model can echo a bare bracketed verse marker or a source with no chapter/name.
    caption = re.sub(
        r"(?m)^[ \t]*(?:\{[ \t]*(?:نص[ \t]+)?(?:آية|اية|الآية|الاية)[ \t]*\}"
        r"|\[[ \t]*(?:نص[ \t]+)?(?:آية|اية|الآية|الاية)[ \t]*\])"
        r"(?:[ \t]*\([ \t]*[:：][ \t]*\d{1,3}[ \t]*\))?[ \t]*$",
        "",
        caption,
    )
    caption = re.sub(r"(?m)^[ \t]*\([ \t]*[:：][ \t]*\d{1,3}[ \t]*\)[ \t]*$", "", caption)

    # The authoritative verse and reference are appended below from the catalogue.
    caption = re.sub(
        r"[\[\(\{]?\s*(?:\u0646\u0635\s+)?"
        r"(?:\u0627\u0644\u0622\u064a\u0629|\u0627\u0644\u0627\u064a\u0629)"
        r"\s+\u0647\u0646\u0627\s*[:\uff1a]?\s*[\]\)\}]?",
        " ",
        caption,
        flags=re.IGNORECASE,
    )
    if ayah_text:
        # Only compare whole lines; the authoritative verse is appended below.
        def verse_line_key(line: str) -> str:
            line = re.sub(r"[\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06ed]", "", line)
            line = line.strip().strip("﴿﴾«»\"'،.!؟").strip()
            return re.sub(r"\s+", " ", line)

        key = verse_line_key(ayah_text)
        duplicate_keys = {key} if key else set()
        # A generator may drop the alif after the leading waw, e.g. والأرض → ولأرض.
        if key.startswith("وال") and len(key) >= 24:
            duplicate_keys.add("و" + key[2:])
        caption = "\n".join(line for line in caption.split("\n") if verse_line_key(line) not in duplicate_keys)
        caption = caption.replace(ayah_text, " ")
        caption = re.sub(r"[\ufd3f\ufd3e\u06de]", "", caption)

    # Remove a reference the model may have included; the source reference is added once.
    range_end = rf"(?:\s*(?:[-–—]|إلى|الى)\s*{last_ayah})?" if first_ayah != last_ayah else ""
    reference_pattern = (
        rf"(?:سورة\s*)?{re.escape(surah)}\s*"
        rf"(?:[|,،:：]\s*|\s+)"
        rf"(?:الآيات|الآية|الايات|الاية)?\s*"
        rf"(?:من\s+)?(?:\d+\s*[:：]\s*)?{first_ayah}{range_end}(?![\d–—-])"
    )
    caption = re.sub(reference_pattern, " ", caption, flags=re.IGNORECASE)
    caption = re.sub(r"\(\s*\)", "", caption)

    # Hashtags belong only in the separate hashtags field.
    caption = re.sub(r"(?<!\w)#[\w\u200c\u200d]+", " ", caption)
    caption = re.sub(r"[ \t]+", " ", caption)
    caption = re.sub(r"\n\s*\n\s*\n+", "\n\n", caption)
    caption = caption.strip()

    raw_values = hashtags if isinstance(hashtags, (list, tuple, set)) else [hashtags]
    unique_hashtags = []
    seen = set()
    for value in raw_values:
        for tag in re.findall(r"(?<!\w)#[\w\u200c\u200d]+", str(value or "")):
            key = tag.casefold()
            if key not in seen:
                seen.add(key)
                unique_hashtags.append(tag)

    return caption, unique_hashtags


def _fetch_vetted_background(pixabay, gemini, pixabay_query: str, topic_summary: str, tmpdir: str) -> str:
    """Downloads config.IMAGE_CANDIDATE_COUNT candidate images and asks
    Gemini (via the reserved image-check key) to reject any that aren't
    decent/halal and pick the best topical match among the rest. Falls back
    to the generic abstract query once if the first batch is fully rejected
    or unavailable. Raises if nothing usable is found either way.

    NOTE: select_best_image() returns the chosen item directly (a local file
    path string, or None) — it does NOT return an integer index.  The old code
    incorrectly compared the returned path to -1 and used it as a list index,
    causing a TypeError at runtime.  The fix: capture the return value as
    `chosen` and check `is None` instead of `< 0`.
    """
    candidates = pixabay.download_candidates(pixabay_query, tmpdir, n=config.IMAGE_CANDIDATE_COUNT)
    chosen = gemini.select_best_image(candidates, topic_summary) if candidates else None

    if chosen is None:
        print("⚠️ No suitable image among primary candidates — trying fallback keywords once.")
        candidates = pixabay.download_candidates(
            config.PIXABAY_FALLBACK_KEYWORDS, tmpdir, n=config.IMAGE_CANDIDATE_COUNT,
            filename_prefix="bg_fallback",
        )
        chosen = gemini.select_best_image(candidates, topic_summary) if candidates else None

    if chosen is None:
        raise RuntimeError(
            f"No compliant/suitable background image found for '{pixabay_query}' "
            f"or the fallback query, even after Gemini vetting."
        )

    return chosen


def _fetch_vetted_video(
    pixabay, gemini, pixabay_query: str, topic_summary: str, tmpdir: str
) -> str | None:
    """Download, review, and return an original accepted Pixabay video.
    Falls back to config.PIXABAY_FALLBACK_KEYWORDS once if the primary query
    yields no accepted candidate, mirroring _fetch_vetted_background's retry logic.
    """
    def _try_query(query: str, prefix: str) -> str | None:
        print(f"[DIAG] _try_query called with query='{query}' prefix='{prefix}'")
        try:
            candidates = pixabay.download_video_candidates(
                query, tmpdir, n=config.IMAGE_CANDIDATE_COUNT,
                filename_prefix=prefix,
            )
            if not candidates:
                return None

            review_copies = []
            for i, video_path in enumerate(candidates):
                review_path = os.path.join(tmpdir, f"{prefix}_review_{i}.mp4")
                try:
                    pixabay.create_review_copy(video_path, review_path)
                    review_copies.append(review_path)
                except Exception as e:
                    print(f"⚠️ Failed to create review copy for {video_path}: {e}")
                    continue

            if not review_copies:
                return None

            selected_review = gemini.select_best_video(review_copies, topic_summary)
            if selected_review is None:
                return None

            idx = review_copies.index(selected_review)
            return candidates[idx]
        except Exception as e:
            print(f"⚠️ Video pipeline failed for query '{query}': {e}")
            return None

    result = _try_query(pixabay_query, "bg_video_candidate")
    if result is not None:
        return result

    print("⚠️ No suitable video among primary candidates — trying fallback keywords once.")
    return _try_query(config.PIXABAY_FALLBACK_KEYWORDS, "bg_video_fallback")


def today_baghdad() -> datetime:
    return datetime.now(pytz.timezone(config.BAGHDAD_TZ))


def _check_required_env_vars(names: list[str]) -> None:
    """Use config's validator when available, with a compatibility fallback."""
    validator = getattr(config, "check_required_env_vars", None)
    if callable(validator):
        validator(names)
        return
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        print(f"❌ Missing environment variables: {', '.join(missing)}", file=sys.stderr)
        raise SystemExit(1)


def _require_env(name: str) -> str:
    getter = getattr(config, "require_env", None)
    if callable(getter):
        return getter(name)
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _optional_env(name: str, default: str = "") -> str:
    getter = getattr(config, "optional_env", None)
    if callable(getter):
        return getter(name, default)
    return os.environ.get(name, default)


def _load_json_secret(loader_name: str, encoded_name: str, raw_name: str) -> str:
    loader = getattr(config, loader_name, None)
    if callable(loader):
        return loader()
    encoded = os.environ.get(encoded_name)
    if encoded:
        import base64
        try:
            return base64.b64decode(encoded, validate=True).decode("utf-8")
        except Exception as exc:
            raise RuntimeError(f"Invalid {encoded_name}: {exc}") from exc
    return _require_env(raw_name)


def _get_today_theme_from_weekly_plan(now: datetime) -> tuple[str | None, str | None]:
    """Read today's theme from the active weekly plan, failing open safely."""
    try:
        from core.container import container

        planning_service = container.resolve("weekly_planning_service")
        active_plan = planning_service.get_active_plan()
        if active_plan is None:
            return None, None
        plan_data = active_plan.plan
        if not isinstance(plan_data, dict) or "days" not in plan_data:
            return None, None
        day_name = now.strftime("%A").lower()
        day_data = plan_data["days"].get(day_name)
        if not isinstance(day_data, dict):
            return None, None
        return day_data.get("day_theme"), day_data.get("visual_mood")
    except Exception as e:
        print(f"⚠️ Failed to read weekly plan theme, continuing without it: {e}")
        return None, None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dry-run", action="store_true",
        default=(os.getenv("DRY_RUN") or "").strip().casefold() == "true",
    )
    args = parser.parse_args()

    _check_required_env_vars(REQUIRED_VARS)

    notifier = TelegramNotifier(_require_env("TELEGRAM_BOT_TOKEN"), _require_env("TELEGRAM_CHAT_ID"))
    sheets = SheetsClient(
        _load_json_secret("load_sheets_service_account_json", "GOOGLE_SERVICE_ACCOUNT_JSON_B64", "GOOGLE_SERVICE_ACCOUNT_JSON"),
        _require_env("GOOGLE_SHEET_ID"),
    )

    try:
        if sheets.is_paused():
            print("System is paused (system_status=paused). Exiting.")
            return

        now = today_baghdad()
        day_theme, visual_mood = _get_today_theme_from_weekly_plan(now)
        date_str = now.strftime("%Y-%m-%d")
        month_label = now.strftime("%Y-%m")
        week_start = sunday_of(now.date()).isoformat()

        plan = sheets.get_today_plan(date_str)
        if not plan:
            raise CriticalError(f"لا توجد خطة أسبوعية لهذا اليوم ({date_str})؛ لن يتم إنشاء منشور خارج الخطة.")
        post_count = int(plan.get("post_count", 0) or 0)
        if post_count not in (1, 2):
            raise CriticalError(f"عدد منشورات الخطة غير صالح للتاريخ {date_str}: {post_count}")
        history = sheets.get_weekly_content_history(week_start)
        recent_explanations = list(history["explanations"])

        # Launch the one explicitly dated, curated pilot. The selector
        # returns None for every other date/slot; an explicit false disables it.
        curated_enabled = os.getenv("CURATED_HADITH_ENABLED", "true")
        curated_slots = {
            i: selected_curated_hadith(now.date(), i, curated_enabled)
            for i in range(1, post_count + 1)
        }

        storybeat_enabled = storybeat_slot(now.date(), 1, os.getenv("CREATIVE_STORYBEAT_ENABLED"))
        if storybeat_enabled and (date_str, 1) not in history["post_indexes"]:
            try:
                storybeat_enabled = allowed_with_plan(
                    sheets.read_weekly_planned_ayah_keys(week_start), history["ayah_keys"],
                )
            except Exception as exc:
                storybeat_enabled = False
                print(f"Held-out storybeat skipped: plan read could not be verified ({type(exc).__name__}).")

        gemini_keys = [
            _optional_env("GEMINI_API_KEY_1"),
            _optional_env("GEMINI_API_KEY_2"),
            _optional_env("GEMINI_API_KEY_3"),
        ]
        gemini = GeminiClient(gemini_keys, image_check_key=_require_env("GEMINI_API_KEY_IMAGE_CHECK"))
        pixabay = PixabayClient(_require_env("PIXABAY_API_KEY"))
        video_creator = VideoCreator()

        if args.dry_run:
            print(f"[DRY RUN] Would generate {post_count} post(s) for {date_str} from weekly plan {week_start}")
            if calendar_slot(date_str, 1, post_count) and (date_str, 1) not in history["post_indexes"]:
                print("[DRY RUN] Slot 1 calendar motion; slot 2 stays legacy.")
            if storybeat_enabled and (date_str, 1) not in history["post_indexes"]:
                print("[DRY RUN] Would replace slot 1 with the held-out two-beat Quran Reel")
            for slot, curated in curated_slots.items():
                if curated and (date_str, slot) not in history["post_indexes"]:
                    print(f"[DRY RUN] Would replace slot {slot} with the curated silent hadith")
            return

        drive = DriveClient(
            _load_json_secret("load_drive_oauth_token_json", "GOOGLE_OAUTH_TOKEN_JSON_B64", "GOOGLE_OAUTH_TOKEN_JSON"),
            _require_env("GOOGLE_DRIVE_FOLDER_ID"),
        )
        month_folder_id = drive.get_or_create_month_folder(month_label)
        try:
            if not any(curated_slots.values()):
                video_creator.choose_music()  # maintain the normal verse-day preflight
        except FileNotFoundError as exc:
            raise CriticalError(str(exc)) from exc

        generated = 0
        for i in range(1, post_count + 1):
            try:
                if (date_str, i) in history["post_indexes"]:
                    print(f"✓ Post slot {date_str} #{i} already exists; skipping to prevent duplicate generation.")
                    continue
                calendar_motion = calendar_slot(date_str, i, post_count)
                curated = curated_slots[i] if not calendar_motion else None
                storybeat = storybeat_enabled and i == 1 and not curated and not calendar_motion
                if storybeat:
                    verse, content = storybeat_content()
                    planned_topic = "مساندة من يثقل عليه يومه"
                    source_text = verse["text"]
                    verse_reference = format_verse_reference(verse)
                    ayah_key = verse["key"]
                    ayah_text = source_text
                    visual_style = STORYBEAT_STYLE
                    print(f"Held-out two-beat editorial replacement {date_str}/{i}; outside opener study.")
                elif curated:
                    # Do not include this one-off content and audio change in
                    # either experimental opener arm; no generated religious copy.
                    content = curated.editorial_content()
                    planned_topic = "الدعاء حين يطول الانتظار"
                    source_text = curated.quote
                    verse_reference = curated.video_reference
                    ayah_key = ayah_text = ""
                    visual_style = HADITH_STYLE
                    print(f"Curated editorial replacement {date_str}/{i}; outside opener study.")
                else:
                    planned_topic = str(plan.get(f"post_{i}_topic") or "").strip()
                    verse_key = str(plan.get(f"post_{i}_ayah_key") or "").strip()
                    if not planned_topic or not verse_key:
                        raise CriticalError(f"الخطة الأسبوعية لا تحتوي موضوعاً وآية للمنشور #{i} في {date_str}.")
                    if verse_key in history["ayah_keys"]:
                        raise CriticalError(f"الآية {verse_key} مستخدمة مسبقاً هذا الأسبوع؛ أعد إنشاء الخطة الأسبوعية.")
                    verse = verse_by_key(verse_key)

                    content = gemini.generate_hope_post_content(
                        planned_topic,
                        verse["text"],
                        f"{verse['surah']} {verse['key']}",
                        recent_explanations,
                        learned_hook_guidance=str(plan.get(f"post_{i}_hook_guidance") or ""),
                    )
                    content["hook_line"] = content["hook_line"].strip()
                    variant = planned_hook_variant(now.date(), i)
                    if variant == SITUATION:
                        try:
                            content["hook_line"] = gemini.rewrite_situation_hook(
                                planned_topic, content["hook_line"], verse["text"],
                                content["iraqi_explanation"],
                            )
                        except Exception as exc:
                            # Existing validated opener remains safe. Label separately,
                            # so degraded runs do not contaminate either cohort.
                            variant = FALLBACK
                            print(f"Opener experiment fell back for slot {i}: {type(exc).__name__}")
                    print(f"Opener study slot {date_str}/{i}: {variant or 'not_enrolled'}")
                    content["fact_line"] = content["iraqi_explanation"].strip()
                    clean_caption, clean_hashtags = _prepare_caption_and_hashtags(
                        content.get("caption_arabic", ""),
                        content.get("hashtags", ""),
                        verse,
                    )
                    verse_reference = format_verse_reference(verse)
                    content["caption_arabic"] = (
                        f"{clean_caption}\n\n\ufd3f{verse['text']}\ufd3e\n({verse_reference})"
                    ).strip()
                    if explanation_is_duplicate(content["fact_line"], recent_explanations):
                        raise ValueError("تفسير الآية مكرر أو قريب جداً من شرح سابق في هذا الأسبوع؛ أعد المحاولة.")

                    # Keep the normalized, deduplicated hashtags as tokens for Daily_Log.
                    content["hashtags"] = clean_hashtags

                    source_text = verse["text"]
                    ayah_key = verse["key"]
                    ayah_text = source_text
                    visual_style = CALENDAR_STYLE if calendar_motion else experiment_style(variant)

                # ── Step 6/7: Validate ALL required fields ──────────────────
                # This gate must run before ANY media operation so that a bad
                # generation response is caught here with a clear message
                # rather than as a cryptic KeyError inside the media stage.
                _REQUIRED = [
                    "topic_slug", "hook_line", "fact_line", "cta_line",
                    "pixabay_query", "caption_arabic", "hashtags",
                ]
                _missing = [f for f in _REQUIRED if not content.get(f)]
                if _missing:
                    raise ValueError(
                        f"Content generation incomplete — missing required fields: {_missing}. "
                        f"Present keys: {list(content.keys())}"
                    )

                # Download and vet a fresh free stock photograph for every post.
                with tempfile.TemporaryDirectory() as tmpdir:
                    bg_path = os.path.join(tmpdir, "bg.jpg")
                    topic_summary = f"{planned_topic} — {source_text} — {content['fact_line']}"
                    final_pixabay_query = content["pixabay_query"]
                    if visual_mood:
                        final_pixabay_query = f"{final_pixabay_query} {visual_mood}"
                    output_filename = f"post_{date_str}_{i}.mp4"
                    if calendar_motion:
                        done, two = sheets.calendar_publication_status(now.date())
                        video_path = render_motion(
                            os.path.join(tmpdir, output_filename), day=now.date(),
                            completed=done, double=two, verse=source_text,
                            reference=verse_reference, hook=content["hook_line"],
                            reflection=content["fact_line"],
                        )
                        music_filename = ""
                    else:
                        bg_path = _fetch_vetted_background(
                            pixabay, gemini, final_pixabay_query, topic_summary, tmpdir,
                        )
                    weights = None if curated or calendar_motion else json.loads(plan.get("music_weights_json") or "{}")
                    if storybeat:
                        try:
                            video_path, music_filename = video_creator.build_storybeat_video(
                                bg_path, source_text, verse_reference, content["fact_line"],
                                tmpdir, output_filename, content["hook_line"], weights,
                            )
                        except Exception as exc:
                            # Keep the existing slot even if the optional render fails.
                            visual_style = STORYBEAT_FALLBACK_STYLE
                            print(f"Storybeat render fell back to static ({type(exc).__name__}).")
                    if not calendar_motion and (not storybeat or visual_style == STORYBEAT_FALLBACK_STYLE):
                        video_path, music_filename = video_creator.build_post_video(
                            bg_path, source_text, verse_reference,
                            content["fact_line"], tmpdir, output_filename,
                            hook_line=content["hook_line"], music_weights=weights,
                            hadith=bool(curated),
                        )

                    drive_file_id = drive.upload_video(
                        video_path,
                        os.path.basename(video_path),
                        month_folder_id,
                    )
                    drive.make_public(drive_file_id)

                # Enforce the current policy even when the weekly sheet still
                # contains previous 19:00/23:00 values.
                default_time = "13:00" if post_count == 2 and i == 1 else "18:00"
                scheduled_time_hhmm = str(plan.get(f"post_{i}_time") or default_time).strip()
                try:
                    datetime.strptime(scheduled_time_hhmm, "%H:%M")
                except ValueError as exc:
                    raise CriticalError(
                        f"Invalid planned time in Current_Plan for post_{i}_time: "
                        f"{scheduled_time_hhmm!r}; expected HH:MM Baghdad time."
                    ) from exc
                # post_N_time from the weekly plan is Baghdad-local (best audience
                # engagement hours). Everything else in Daily_Log (published_at,
                # cleaned_at) is stored in UTC via datetime.utcnow(), and publish.py
                # compares scheduled_time against UTC — so convert here to keep the
                # whole sheet on one consistent clock.
                baghdad_tz = pytz.timezone(config.BAGHDAD_TZ)
                naive_local = datetime.strptime(f"{date_str} {scheduled_time_hhmm}", "%Y-%m-%d %H:%M")
                scheduled_dt_utc = baghdad_tz.localize(naive_local).astimezone(pytz.utc)
                scheduled_time_iso = scheduled_dt_utc.strftime("%Y-%m-%dT%H:%M:%S")

                sheets.append_daily_log({
                    "date": date_str,
                    "post_index": i,
                    "topic_slug": content["topic_slug"],
                    "hook_line": content["hook_line"],
                    "fact_line": content["fact_line"],
                    "cta_line": content["cta_line"],
                    "caption_arabic": content["caption_arabic"],
                    "hashtags": " ".join(content.get("hashtags", [])),
                    "background_query": content.get("pixabay_query", ""),
                    "ayah_key": ayah_key,
                    "ayah_text": ayah_text,
                    "iraqi_explanation": content["fact_line"],
                    "music_file": music_filename,
                    "visual_style": visual_style,
                    "drive_file_id": drive_file_id,
                    "scheduled_time": scheduled_time_iso,
                    "status": config.STATUS_READY,
                    "published_at": "",
                    "cleaned_at": "",
                })
                generated += 1
                if ayah_key:
                    history["ayah_keys"].add(ayah_key)
                history["explanations"].append(content["fact_line"])
                recent_explanations.append(content["fact_line"])
                history["post_indexes"].add((date_str, i))

            except CriticalError:
                raise
            except FileNotFoundError as e:
                raise CriticalError(str(e)) from e
            except AllKeysExhaustedError as e:
                raise CriticalError(f"كل مفاتيح Gemini استُنفدت: {e}")
            except ImageVettingError as e:
                # Image vetting is a hard prerequisite: we must not publish
                # without a vetted background image.  Escalate to CriticalError
                # so the whole day's run stops immediately rather than silently
                # skipping the image-selection step.
                raise CriticalError(f"فشل فحص الصور عبر Gemini Vision: {e}")
            except Exception:
                handle_unexpected(notifier, "phase5_6/scripts/daily_generate.py")
                continue  # try the next post rather than aborting the whole day

        notifier.notify_success(f"تم توليد {generated}/{post_count} منشور ليوم {date_str}")

    except CriticalError as e:
        notifier.alert_critical("فشل التوليد اليومي", str(e))
        sys.exit(1)
    except RecoverableError as e:
        print(f"Recoverable error, will retry next run: {e}")


if __name__ == "__main__":
    main()
