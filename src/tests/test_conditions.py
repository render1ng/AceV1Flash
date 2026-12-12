"""The DiT's language line is always one language code, as in training."""

from acemusic.lm.conditions import Condition, dit_language, format_condition


def test_instrumental_lyrics_are_zxx():
    assert dit_language(None, "[Intro - Piano]\n\n[Outro]") == "zxx"
    assert dit_language("en", "") == "zxx"


def test_the_plans_first_code_is_kept():
    assert dit_language("ko", "[Verse]\nhello there") == "ko"
    assert dit_language("zh, en", "[Verse]\n你好") == "zh"


def test_missing_or_unknown_is_identified_from_the_lyrics():
    assert dit_language(None, "[Verse 1]\n清晨七点便利店 雾气糊了玻璃面 伸手去够关东煮") == "zh"
    assert dit_language("unknown", "[Verse]\nI walk along the empty road tonight, thinking of you") == "en"


def test_format_condition_never_writes_na():
    _, lyric = format_condition(
        Condition(caption="c", lyrics="[Verse]\nLa nuit tombe sur la ville et je pense à toi", duration_seconds=30)
    )
    assert lyric.startswith("# Languages\nfr\n")
