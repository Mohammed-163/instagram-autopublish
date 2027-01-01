"""
Gemini API wrapper backed by the new google-genai SDK.

Uses GeminiRotationEngine (operational/gemini_rotation.py) for
production-ready 2-level key×model rotation with health tracking,
cooldown management, and structured logging.

Legacy API (google.generativeai / genai.configure) is no longer used.
"""
from __future__ import annotations

import json
import re
import sys
import os

# Ensure project root is on path so operational module is findable
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from operational.gemini_rotation import (
    GeminiRotationEngine,
    AllCombinationsExhaustedError,
    FREE_MODELS,
)
from . import config


class AllKeysExhaustedError(Exception):
    """Raised when every key×model combination is exhausted."""


class ImageVettingError(Exception):
    """Raised when the Gemini Vision image-vetting call fails (API error, bad key,
    unreadable file, or unparseable response. Distinct from a rejection result
    (selected_index == -1), which is a normal outcome and returns None instead.
    """


class GeminiClient:
    """
    Drop-in replacement backed by GeminiRotationEngine.

    Publishing copy prefers the strongest verified free model; analysis
    uses the cheaper stable Flash-Lite tier with independent fallbacks.
    """

    def __init__(self, api_keys: list, image_check_key: str = "", *, analysis: bool = False):
        text_models = ["gemini-3.8-flash", *FREE_MODELS]
        allowed = FREE_MODELS if analysis else text_models
        primary = config.LEARNING_MODEL if analysis else config.DEFAULT_TEXT_MODEL
        fallback = "gemini-3.5-flash-lite" if analysis else "gemini-3.8-flash"
        self._preferred_model = primary if primary in allowed else fallback
        models = list(dict.fromkeys([self._preferred_model, *allowed]))
        self._engine = GeminiRotationEngine(
            api_keys=api_keys, models=models, image_check_key=image_check_key,
        )

    @staticmethod
    def _normalize_iraqi_dialect(data: dict) -> dict:
        """Prefer the unambiguous Iraqi word for tomorrow in generated copy."""
        for field in (
            "hook_line",
            "iraqi_explanation",
            "fact_line",
            "cta_line",
            "caption_arabic",
        ):
            value = data.get(field)
            if isinstance(value, str):
                data[field] = re.sub(r"(?<!\w)وثكل(?!\w)", "واتّكل", value.replace("باكر", "باجر"))
        return data

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _call_with_fallback(self, prompt: str) -> str:
        """Try all key×model combos; raise AllKeysExhaustedError on total failure."""
        try:
            return self._engine.generate(prompt, preferred_model=self._preferred_model)
        except AllCombinationsExhaustedError as exc:
            raise AllKeysExhaustedError(str(exc)) from exc

    @staticmethod
    def _extract_json(text: str) -> dict:
        cleaned = re.sub(r"^```json\s*|```\s*$", "", text.strip(), flags=re.MULTILINE)
        return json.loads(cleaned)

    def _word_count_ok(self, text: str, field: str) -> bool:
        lo, hi = config.WORD_LIMITS[field]
        count = len(text.strip().split())
        return lo <= count <= hi

    # ------------------------------------------------------------------
    # Content generation
    # ------------------------------------------------------------------
    def generate_post_content(
        self,
        recent_topics: list,
        post_type: str = "quick_psychological_fact",
        day_theme: str | None = None,
        visual_mood: str | None = None,
    ) -> dict:
        avoid_list = ", ".join(recent_topics) if recent_topics else "(لا يوجد سجل سابق بعد)"
        day_context = ""
        if day_theme is not None or visual_mood is not None:
            day_context = (
                f"\nوجّه المحتوى ليتماشى مع موضوع اليوم المخطط له: {day_theme} "
                f"(بنبرة بصرية: {visual_mood}).\n"
            )

        prompt = f"""أنت كاتب محتوى متخصص بـ"حقائق نفسية سريعة" لمنشورات انستغرام قصيرة (فئة: {post_type}).

مواضيع نُشرت مسبقاً ويجب تجنب تكرارها: {avoid_list}
{day_context}

المطلوب: حقيقة نفسية واحدة، مثبتة علمياً وموثوقة فعلاً (وليست خرافة شائعة أو معلومة غير مؤكدة).
إذا لم تكن متأكداً 100% من صحة معلومة معينة علمياً، اختر موضوعاً نفسياً آخر تكون واثقاً منه بدلاً منها.
لا تقدم أي تشخيص أو نصيحة طبية/علاجية مباشرة.

التزم بميزانية الكلمات التالية بدقة:
- hook_line: 4-6 كلمات (جملة تلفت الانتباه، سؤال أو صدمة قصيرة)
- fact_line: 8-12 كلمة (الحقيقة نفسها بوضوح تام)
- cta_line: 3-5 كلمات. يجب أن تكون دعوة فعلية ومحددة للحفظ، تربط الفائدة مباشرة
  بمحتوى fact_line نفسه (مثال على الأسلوب المطلوب: "احفظه قبل أن تنساه،"
  "احفظه لتطبّقه لاحقاً،" "شارك من يحتاجه الآن"). ممنوع استخدام صيغ عامة غامضة
  لا ترتبط بمضمون الحقيقة نفسها (مثل "احفظ المقطع للهدوء السريع" أو
  "احفظه لوقت لاحق" بدون سبب واضح).

أخرج الناتج بصيغة JSON فقط، بدون أي نص أو تنسيق إضافي قبله أو بعده، بالضبط بهذا الشكل:
{{
  "topic_slug": "معرف قصير بالإنجليزية بدون مسافات",
  "hook_line": "...",
  "fact_line": "...",
  "cta_line": "...",
  "pixabay_query": "2-4 english keywords describing a calm/abstract background image that fits the topic"
}}"""

        for attempt in range(3):
            raw = self._call_with_fallback(prompt)
            try:
                data = self._extract_json(raw)
                required = [
                    "topic_slug",
                    "hook_line",
                    "fact_line",
                    "cta_line",
                    "pixabay_query",
                ]
                if not all(key in data for key in required):
                    continue
                return data
            except (json.JSONDecodeError, ValueError):
                continue
        raise ValueError("Failed to generate valid post content after 3 attempts")

    def generate_hope_post_content(
        self,
        planned_topic: str,
        ayah_text: str,
        ayah_reference: str,
        recent_explanations: list[str] | None = None,
        learned_hook_guidance: str = "",
    ) -> dict:
        """Write the Iraqi reflection and caption around an immutable, sourced ayah."""
        recent = "\n".join(
            f"- {item}" for item in (recent_explanations or []) if item
        )

        if learned_hook_guidance.strip():
            hook_guidance = (
                "إرشادات أسلوب الهوك المستفادة من أداء المنشورات "
                "(اتبع الأسلوب ولا تنسخ أي مثال حرفياً): "
                f"{learned_hook_guidance.strip()}"
            )
        else:
            hook_guidance = (
                "لا توجد بيانات كافية إحصائياً عن أداء الهوكات؛ "
                "اكتب هوك عراقياً طبيعياً ومناسباً لموضوع الآية."
            )

        recent = f"{recent}\n{hook_guidance}".strip()

        prompt = f"""أنت محرر محتوى إيماني لمنشورات إنستغرام باللهجة العراقية الطبيعية.

موضوع المنشور المخطط: {planned_topic}
الآية الموثوقة (انسخها كما هي ولا تعد صياغتها): {ayah_text}
مرجع الآية: {ayah_reference}
شروح استُخدمت هذا الأسبوع ويجب تجنب تكرار معناها وصياغتها:
{recent or '(لا توجد شروح سابقة هذا الأسبوع)'}

اكتب شرحاً قصيراً جداً (جملة عراقية واحدة، 8 إلى 16 كلمة) يشرح معنى الآية بلطف،
من دون ادعاء أنها وعد دنيوي مضمون، ومن دون اختلاق تفسير أو حكم شرعي.
اكتب باللهجة العراقية الطبيعية الواضحة، لا بالفصحى ولا بلهجة خليجية. إذا كان المقصود
الغد فاستخدم «باجر» حصراً، ولا تستخدم «باكر» أو «غداً». اكتب «واتّكل على الله» بوضوح،
ولا تبدّل التاء ثاءً. راجع كل مفردة عامية قبل الإخراج.
اكتب hook_line من 5 إلى 12 كلمة باللهجة العراقية، يربط همّاً يومياً
بموضوع الآية ويهيئ لها قبل ظهورها. مثال للرزق: «انت شايل هم رزقك؟ وربك يقول:».
اتبع إرشادات أسلوب الهوك الواردة أعلاه إن وُجدت، لكن لا تنسخها حرفياً.
اجعل الهوك مخصصاً للموضوع، ولا تنسب كلاماً للقرآن.
اكتب جملة افتتاحية عراقية قصيرة، ودعوة تفاعل لطيفة غير ملحّة، وتعليقاً قصيراً.
لا تكتب نص الآية في حقولك؛ سيُضاف النص الأصلي من المصدر بعد التوليد.
pixabay_query يجب أن تكون 2-4 كلمات إنجليزية عن صورة فوتوغرافية هادئة مناسبة للموضوع.

أخرج JSON فقط:
{{
  "topic_slug": "english-short-slug",
  "hook_line": "...",
  "iraqi_explanation": "...",
  "cta_line": "...",
  "pixabay_query": "calm sunrise landscape",
  "caption_arabic": "...",
  "hashtags": "#... #..."
}}"""
        required = [
            "topic_slug",
            "hook_line",
            "iraqi_explanation",
            "cta_line",
            "pixabay_query",
            "caption_arabic",
            "hashtags",
        ]
        for _ in range(3):
            data = self._extract_json(self._call_with_fallback(prompt))
            if all(str(data.get(key, "")).strip() for key in required):
                if not 5 <= len(str(data["hook_line"]).split()) <= 12:
                    continue
                data = self._normalize_iraqi_dialect(data)
                data["fact_line"] = data["iraqi_explanation"]
                return data
        raise ValueError(
            "Gemini did not return all required hope-post fields after 3 attempts"
        )

    def rewrite_situation_hook(
        self, topic: str, original_hook: str, ayah_text: str, reflection: str
    ) -> str:
        """Rewrite only the hook, preserving the verse, reflection and template."""
        prompt = f"""أعد صياغة افتتاحية ريل إيماني باللهجة العراقية.
موضوعه: {topic}
الآية (للسياق فقط، لا تنقلها في الافتتاحية): {ayah_text}
الوقفة (للسياق فقط): {reflection}
الافتتاحية الأصلية: {original_hook}

أعطني سطراً واحداً من 5 إلى 12 كلمة يبدأ بمشهد يومي ملموس يتعلق بالموضوع
(فعل أو لحظة أو تفصيل يلاحظه الشخص)، لا بعنوان مجرد أو افتتاحية «هل تعلم».
مثال للأسلوب فقط: «تطالع شاشة الموبايل وتنتظر الرد اللي ما إجه؟».
لا تنسخ المثال، لا تنقل آية أو رواية، لا تعد بنتيجة أو بموعد، ولا تضف دعوة للتفاعل.
ارجع JSON فقط بالشكل {{"hook_line": "..."}}
"""
        for _ in range(2):
            try:
                data = self._extract_json(self._call_with_fallback(prompt))
                raw = data.get("hook_line") if isinstance(data, dict) else None
                if not isinstance(raw, str) or "\n" in raw or "\r" in raw:
                    continue
                hook = self._normalize_iraqi_dialect({"hook_line": raw.strip()})["hook_line"]
                if (
                    5 <= len(hook.split()) <= 12
                    and hook.casefold() != original_hook.strip().casefold()
                    and not any(marker in hook for marker in ("﴿", "﴾", "قال الله", "يقول الله", "#"))
                ):
                    return hook
            except (json.JSONDecodeError, ValueError):
                continue
        raise ValueError("No valid concrete-situation opener returned")

    def generate_caption_and_hashtags(
        self,
        hook_line: str,
        fact_line: str,
        cta_line: str,
    ) -> dict:
        prompt = f"""أنت كاتب محتوى بارع لمنشورات انستغرام عربية.

المعطيات:
- hook_line: {hook_line}
- fact_line: {fact_line}
- cta_line: {cta_line}

المطلوب: اكتب caption عربية كاملة + 20-25 هاشتاق مناسب.

أخرج JSON فقط:
{{
  "caption_arabic": "...",
  "hashtags": "#tag1 #tag2 ..."
}}"""
        raw = self._call_with_fallback(prompt)
        return self._extract_json(raw)

    def build_monthly_plan(
        self,
        performance_data: str,
        competitor_data: str,
        date_str: str,
    ) -> dict:
        prompt = f"""أنت مستشار استراتيجي لمنصة انستغرام متخصصة بالمحتوى النفسي.

بيانات الأداء الشهري:
{performance_data}

بيانات المنافسين:
{competitor_data}

الشهر المستهدف:
{date_str}

بناءً على البيانات أعلاه، اقترح خطة شهر قادم محسّنة.
أخرج JSON فقط:
{{
  "strategy_summary": "...",
  "recommended_topics": ["topic1", "topic2"],
  "post_frequency": "daily",
  "focus_areas": ["area1", "area2"],
  "avoid_topics": ["topic_to_avoid"]
}}"""
        raw = self._call_with_fallback(prompt)
        return self._extract_json(raw)

    def build_weekly_plan(self, weekly_summary: dict) -> dict:
        prompt = f"""أنت مستشار استراتيجي لمنصة انستغرام متخصصة بالمحتوى النفسي.
خلاصة أداء الأسبوع الماضي:
{weekly_summary}

أنشئ خطة محتوى يومية مفصلة للأسبوع القادم. إذا كانت الخلاصة فارغة فأنشئ خطة ابتدائية معقولة.
أخرج JSON فقط:
{{
  "strategy_summary": "ملخص عام قصير للاستراتيجية هذا الأسبوع",
  "days": {{
    "sunday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}},
    "monday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}},
    "tuesday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}},
    "wednesday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}},
    "thursday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}},
    "friday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}},
    "saturday": {{"day_theme": "...", "visual_mood": "...", "post_count_target": 1}}
  }},
  "avoid_themes": ["موضوع أو نمط بصري يجب تجنبه هذا الأسبوع"]
}}"""
        required = [
            "strategy_summary",
            "days",
            "avoid_themes",
        ]
        expected_days = {
            "sunday",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
        }
        required_day_fields = {"day_theme", "visual_mood", "post_count_target"}
        for attempt in range(3):
            raw = self._call_with_fallback(prompt)
            try:
                data = self._extract_json(raw)
                if not all(key in data for key in required):
                    continue
                days = data["days"]
                if set(days) != expected_days or any(
                    not isinstance(days[day], dict)
                    or not required_day_fields.issubset(days[day])
                    for day in expected_days
                ):
                    continue
                return data
            except (json.JSONDecodeError, ValueError):
                continue
        raise ValueError("Failed to generate valid weekly plan after 3 attempts")

    def build_weekly_content_plan(
        self,
        performance_summary: dict,
        week_start: str,
    ) -> dict:
        """Turn measured prior-post performance into ten distinct upcoming topics."""
        prompt = f"""أنت مخطط محتوى لحساب إنستغرام عراقي ينشر آيات قرآنية باعثة على الأمل.
الأسبوع يبدأ بتاريخ {week_start}.

ملخص لقطات الأداء المقاسة بعمر 24 ساعة خلال آخر 90 يومًا:
{json.dumps(performance_summary, ensure_ascii=False, sort_keys=True)}

سياق المعرفة المستخلصة من Phase 8، إن توفر، موجود داخل phase8_knowledge_context.
تعامل معه كإشارات استكشافية فقط: لا تعتبر confidence دقة تنبؤية، ولا تستنتج السببية،
ولا تتبع أي نمط إذا تعارض مع بيانات الأداء الخام أو كانت عينته غير كافية.
استخدم المعرفة فقط عندما تتوافق مع إشارات الأداء الفعلية، وحوّلها إلى زوايا تحريرية
مناسبة للحساب. لا تذكر أرقام الثقة أو معرفات المعرفة في موضوعات المنشورات.
إذا كانت المعرفة غير متاحة أو فارغة فتجاهلها تمامًا ولا تغيّر سلوك الخطة المعتاد.

أنشئ 10 مواضيع قصيرة ومختلفة لمنشورات الأسبوع القادم. استعمل الموضوعات والزوايا
التي ارتفع معها عدد المشاهدات والحفظ والمشاركة. خصّص موضوعين لزوايا جديدة للاختبار.
إذا كانت العينة صغيرة أو فارغة، اقترح زوايا متنوعة من دون ادعاء وجود نمط مثبت. اجعل
الموضوعات متوازنة بين الرجاء والطمأنينة والدعاء والسعي والرضا والفرح.
لا تكتب آيات؛ سيختارها البرنامج من نص قرآني موثّق ولا يطلب من النموذج تأليفها.
أخرج JSON فقط بهذا الشكل:
{{"posts":[{{"topic":"موضوع عربي قصير","pixabay_query":"peaceful sunrise landscape","hook_guidance":"توجيه واضح لهوك عراقي قصير وصادق"}}]}}
يجب أن يحتوي posts على 10 عناصر بالضبط، وكل topic مختلف."""
        for _ in range(3):
            data = self._extract_json(self._call_with_fallback(prompt))
            posts = data.get("posts") if isinstance(data, dict) else None
            if not isinstance(posts, list) or len(posts) != 10:
                continue
            if any(
                not isinstance(item, dict)
                or not str(item.get("topic", "")).strip()
                for item in posts
            ):
                continue
            topics = [
                " ".join(str(item["topic"]).split()).casefold()
                for item in posts
            ]
            if len(set(topics)) != 10:
                continue
            for item in posts:
                query = str(item.get("pixabay_query", "")).strip()
                item["pixabay_query"] = query or "peaceful nature sunrise"
            return {"posts": posts}
        raise ValueError("Gemini failed to produce ten distinct weekly topics")

    def diagnose_workflow_error(self, error_log: str) -> str:
        prompt = f"""أنت مهندس DevOps خبير. حلل هذا الخطأ واقترح الإصلاح:

{error_log}

أجب بالعربية أو الإنجليزية حسب محتوى الخطأ. قدّم:
1. سبب الخطأ
2. خطوات الإصلاح المقترحة
3. كيفية منع تكراره"""
        return self._call_with_fallback(prompt)

    def select_best_image(self, image_paths: list, topic: str) -> str | None:
        """Vet candidate background images via Gemini Vision and return the path
        of the best acceptable one, or None if no candidate passes vetting.

        Args:
            image_paths: Local file paths returned by PixabayClient.download_candidates().
            topic: Human-readable topic summary used for relevance and compliance scoring.

        Returns:
            The file path of the selected image, or None if Gemini rejects every
            candidate (selected_index == -1) or the list is empty.

        Raises:
            ImageVettingError: If the Gemini Vision API call itself fails, or a
                               candidate image file cannot be read. Callers must NOT
                               silently fall back to the first image on this error.
        """
        if not image_paths:
            return None

        try:
            from google import genai
            from google.genai import types as genai_types
        except ImportError as exc:
            raise ImageVettingError(
                "google-genai is required for image vetting: pip install google-genai"
            ) from exc

        # Prefer the dedicated image-check key so vetting never competes with
        # text-generation quota. Fall back to the first available rotation key.
        api_key = self._engine.image_check_key
        if not api_key:
            available = [key for key in self._engine.api_keys if key]
            if not available:
                raise ImageVettingError(
                    "No Gemini API key available for image vetting "
                    "(set GEMINI_API_KEY_IMAGE_CHECK or at least one GEMINI_API_KEY_N)."
                )
            api_key = available[0]

        # Build a multimodal content list: one image-bytes part + label per candidate,
        # then a single text instruction.
        # The previous implementation called img.get('tags', ...) on string paths —
        # that raised AttributeError which was silently swallowed by a bare
        # "except Exception: pass", causing the first image to always be returned
        # without any real vetting. Here we send the actual JPEG bytes so Gemini
        # can inspect the images directly.
        parts = []
        for i, path in enumerate(image_paths):
            try:
                with open(path, "rb") as fh:
                    image_bytes = fh.read()
            except OSError as exc:
                raise ImageVettingError(
                    f"Cannot read candidate image {path!r}: {exc}"
                ) from exc
            parts.append(
                genai_types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
            )
            parts.append(genai_types.Part.from_text(text=f"[صورة {i + 1}]"))

        n = len(image_paths)
        parts.append(
            genai_types.Part.from_text(
                text=(
                    f'من الصور أعلاه ({n} صورة مُرقَّمة من 1 إلى {n})، '
                    f'اختر أفضل صورة خلفية لمنشور انستغرام عن: "{topic}".\n'
                    f'شروط القبول: الصورة لائقة، خالية من محتوى غير لائق '
                    f'(كحول/عري/عنف)، ومناسبة بصرياً للموضوع.\n'
                    f'إذا لم تجد أي صورة مقبولة اختر selected_index: -1.\n'
                    f'أخرج JSON فقط:\n'
                    f'{{"selected_index": <عدد صحيح 1-{n} أو -1>, "reason": "..."}}'
                )
            )
        )

        # Call Gemini Vision (bypasses rotation engine — intentional: image vetting
        # must not consume text-generation quota).
        try:
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=config.IMAGE_VETTING_MODEL,
                contents=parts,
            )
            raw = resp.text
            if raw is None:
                raise ImageVettingError(
                    "Gemini returned an empty response during image vetting "
                    f"(model={config.IMAGE_VETTING_MODEL})."
                )
        except ImageVettingError:
            raise
        except Exception as exc:
            raise ImageVettingError(
                f"Gemini Vision API call failed during image vetting: {exc}"
            ) from exc

        # Parse the 1-based index returned by Gemini.
        try:
            result = self._extract_json(raw)
            raw_idx = int(result.get("selected_index", -1))
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            raise ImageVettingError(
                f"Cannot parse Gemini image-selection response: {raw!r}"
            ) from exc

        if raw_idx == -1:
            # Gemini explicitly rejected every candidate.
            return None

        idx = raw_idx - 1  # convert 1-based (Gemini) → 0-based (Python)
        if 0 <= idx < len(image_paths):
            return image_paths[idx]

        # Gemini returned an out-of-range index — treat as rejection.
        return None

    def select_best_video(self, video_paths: list, topic: str) -> str | None:
        """Vet candidate MP4 videos via Gemini and return the best acceptable path."""
        if not video_paths:
            return None

        try:
            from google import genai
            from google.genai import types as genai_types
        except Exception as exc:
            print(f"⚠️ Gemini video vetting failed, likely unsupported input: {exc}")
            return None

        api_key = self._engine.image_check_key
        if not api_key:
            available = [key for key in self._engine.api_keys if key]
            if not available:
                print("⚠️ Gemini video vetting failed: no Gemini API key available")
                return None
            api_key = available[0]

        for path in video_paths:
            try:
                with open(path, "rb") as fh:
                    video_bytes = fh.read()
                parts = [
                    genai_types.Part.from_bytes(
                        data=video_bytes,
                        mime_type="video/mp4",
                    ),
                    genai_types.Part.from_text(
                        text=(
                            f'هل هذا الفيديو مناسب كخلفية لمنشور عن: "{topic}"؟ '
                            "تحقق من الملاءمة البصرية للموضوع وخلوه من العري، الكحول، "
                            "السجائر، العنف، الدم، الجرائم، الرموز الدينية غير المحايدة، "
                            "وأي محتوى غير لائق آخر. أخرج JSON فقط: "
                            '{"accepted": true/false, "reason": "..."}'
                        )
                    ),
                ]
                client = genai.Client(api_key=api_key)
                resp = client.models.generate_content(
                    model=config.IMAGE_VETTING_MODEL,
                    contents=parts,
                )
                raw = resp.text
                if raw is None:
                    raise ValueError("empty response")
                result = self._extract_json(raw)
                if result.get("accepted") is True:
                    return path
                print(
                    f"⚠️ Gemini rejected video candidate {path!r}: "
                    f"{result.get('reason', 'no reason given')}"
                )
            except Exception as exc:
                print(f"⚠️ Gemini video vetting failed for {path!r}: {exc}")
                continue

        return None
