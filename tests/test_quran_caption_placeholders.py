from phase5_6.scripts.daily_generate import _prepare_caption_and_hashtags


VERSE = {
    "text": "وَفِي السَّمَاءِ رِزْقُكُمْ وَمَا تُوعَدُونَ",
    "key": "51:22",
    "surah": "الذاريات",
    "ayah": 22,
}


def test_removes_bare_placeholder_and_orphan_reference_lines():
    body = "مرات نحتار.\n\n{آية}\n( :51)\n\nالحمد لله على كل حال."
    clean, tags = _prepare_caption_and_hashtags(body, ["#طمأنينة", "#طمأنينة"], VERSE)
    assert clean == "مرات نحتار.\n\nالحمد لله على كل حال."
    assert tags == ["#طمأنينة"]


def test_preserves_arabic_prose_numbers_and_other_brackets():
    body = "تأملت آية اليوم (51:22)\n[تنبيه]\nخطوة ٥١، مو رقم عشوائي."
    clean, _ = _prepare_caption_and_hashtags(body, [], VERSE)
    assert clean == body


def test_removes_same_line_variant_with_arabic_digits():
    body = "قبل\n[نص الاية] ( ：٥١ )\nبعد"
    clean, _ = _prepare_caption_and_hashtags(body, [], VERSE)
    assert clean == "قبل\n\nبعد"
