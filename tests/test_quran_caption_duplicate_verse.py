from phase5_6.scripts.daily_generate import _prepare_caption_and_hashtags


VERSE = {
    "text": "وَالْأَرْضَ فَرَشْنَاهَا فَنِعْمَ الْمَاهِدُونَ",
    "key": "51:48",
    "surah": "الذاريات",
    "ayah": 48,
}


def test_bare_duplicate_missing_alif_removed_without_losing_prose():
    caption = "مرات نحس الدنيا ضاقت.\n\nوَلْأَرْضَ فَرَشْنَاهَا فَنِعْمَ الْمَاهِدُونَ \n\nخلونا نتفكر."
    clean, _ = _prepare_caption_and_hashtags(caption, [], VERSE)
    assert clean == "مرات نحس الدنيا ضاقت.\n\nخلونا نتفكر."


def test_undecorated_duplicate_only_removed_as_whole_line():
    caption = "والأرض فرشناها فنعم الماهدون.\nنقرأ والأرض فرشناها فنعم الماهدون في السورة."
    clean, _ = _prepare_caption_and_hashtags(caption, [], VERSE)
    assert clean == "نقرأ والأرض فرشناها فنعم الماهدون في السورة."
