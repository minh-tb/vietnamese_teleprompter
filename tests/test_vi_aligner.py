import unicodedata

import pytest

from backend.vi_aligner import VietnameseAligner, syllable_similarity


@pytest.mark.parametrize(("a", "b", "score"), [
    ("ĐƯỢC", unicodedata.normalize("NFD", "được"), 1),
    ("năm", "nắm", .84), ("má", "mà", .84), ("đã", "da", 0), ("ấm", "ăm", 0),
    ("giữ", "dữ", .72), ("trương", "chương", .72), ("rồi", "dồi", .72),
    ("xong", "son", .72), ("nghỉ", "ngỉ", .72), ("các", "cát", .72),
    ("kỹ", "cỉ", .72), ("ghi", "gi", .72),
])
def test_similarity(a, b, score):
    assert syllable_similarity(a, b) == score


def follow(script):
    a = VietnameseAligner()
    a.load_script(script)
    return a


def test_incremental_and_punctuation():
    a = follow("• Xin chào! — ... Việt Nam.")
    assert (a.cursor_index, a.active_index) == (-1, 1)
    text = ""
    for i, (word, expected) in enumerate(zip("XIN CHÀO VIỆT NAM".split(), [1, 4, 5, 6])):
        text += " " + word
        a.process_asr_update(text, segment_id=0, now=i * .25)
        assert a.cursor_index == expected and a.on_script
    assert a.active_index is None
    assert a.speaking_rate_sps == pytest.approx(4)


def test_accents_and_multiword_numbers():
    a = follow("Dữ liệu chương trình năm 2026 đạt 100% mục tiêu")
    text = "GIỮ LIỆU TRƯƠNG TRÌNH NĂM HAI NGHÌN KHÔNG TRĂM HAI MƯƠI"
    a.process_asr_update(text)
    assert a.cursor_index == 4
    a.process_asr_update(text + " SÁU ĐẠT MỘT TRĂM PHẦN")
    assert a.cursor_index == 6
    a.process_asr_update(text + " SÁU ĐẠT MỘT TRĂM PHẦN TRĂM MỤC TIÊU")
    assert a.cursor_index == 9


@pytest.mark.parametrize(("script", "speech", "cursor"), [
    ("Công nghệ AI đang thay đổi", "công nghệ ê gi đang", 3),
    ("Công nghệ AI đang thay đổi", "công nghệ đang", 3),
    ("Chiến lược Content Marketing giúp tăng doanh thu", "chiến lược con tèn mác giúp", 4),
    ("Chiến lược Content Marketing giúp tăng doanh thu", "chiến lược giúp", 1),
    ("Chiến lược Content Marketing giúp tăng doanh thu", "chiến lược giúp tăng", 5),
    ("AI và bạn", "ây ai và", 1),
])
def test_oov_bridges(script, speech, cursor):
    a = follow(script)
    a.process_asr_update(speech)
    assert a.cursor_index == cursor


def test_endpoint_and_history_boundaries():
    a = follow("Xin chào mọi người đến với Việt Nam")
    a.process_asr_update("XIN CHÀO MỌI NGƯỜI", segment_id=0, is_endpoint=True)
    a.process_asr_update("ĐẾN", segment_id=1)
    assert a.cursor_index == 4
    a.seek(5)
    assert not a.on_script and a.active_index == 6
    a.process_asr_update("VIỆT", segment_id=2)
    a.reset_asr_history()
    assert not a.on_script and a.cursor_index == 6
    a.process_asr_update("NAM", segment_id=3)
    assert a.cursor_index == 7
    a.reset()
    assert a.cursor_index == -1 and not a.on_script


def test_pause_clears_incomplete_phrases():
    a = follow("100% thành công")
    a.process_asr_update("một trăm phần")
    assert a.cursor_index == -1
    a.reset_asr_history()
    a.process_asr_update("trăm", segment_id=1)
    assert a.cursor_index == -1 and not a.on_script


def test_late_word_advances_on_quiet_frame_then_silence_brakes():
    a = follow("mời các bạn")
    a.process_asr_update("mời", now=0)
    late = a.process_asr_update("mời các", vad_speech=False, now=.25)
    assert (late["cursor_index"], late["active_index"]) == (1, 2)
    assert late["on_script"] and late["confidence"] == 1
    a.process_asr_update("mời các", vad_speech=False, now=.282)
    assert a.cursor_index == 1 and not a.on_script and a.confidence == 0
    a.process_asr_update("mời các bạn", now=.55)
    assert a.cursor_index == 2 and a.on_script


def test_quiet_mic_tracks_new_matches_but_not_ad_libs_or_incomplete_numbers():
    a = follow("đạt 100% mục tiêu")
    a.process_asr_update("ĐẠT", vad_speech=False, now=0)
    assert a.cursor_index == 0 and a.on_script
    a.process_asr_update("ĐẠT MỘT TRĂM", vad_speech=False, now=.25)
    assert a.cursor_index == 0 and not a.on_script
    a.process_asr_update("ĐẠT MỘT TRĂM PHẦN TRĂM", vad_speech=False, now=.6)
    assert a.cursor_index == 1 and a.on_script
    a.process_asr_update("ĐẠT MỘT TRĂM PHẦN TRĂM ngoài lề", vad_speech=False, now=.7)
    assert a.cursor_index == 1 and not a.on_script


def test_quiet_endpoint_commits_immediately_and_never_replays():
    a = follow("xin chào mọi người")
    a.process_asr_update("xin", segment_id=1)
    a.process_asr_update("xin chào", segment_id=1, vad_speech=False, is_endpoint=True)
    assert a.cursor_index == 1 and a.active_index == 2 and not a.on_script
    a.process_asr_update("", segment_id=2, vad_speech=False)
    assert a.cursor_index == 1 and not a.on_script
    a.process_asr_update("mọi", segment_id=2)
    assert a.cursor_index == 2 and a.on_script
    a.process_asr_update("mọi người", segment_id=2, vad_speech=False, is_endpoint=True)
    assert a.cursor_index == 3 and a.active_index is None and not a.on_script
    a.reset_asr_history()
    a.process_asr_update("ngoài", segment_id=3)
    assert a.cursor_index == 3 and not a.on_script


def test_long_cumulative_update_does_not_drop_its_start():
    a = follow("xin " * 80)
    a.process_asr_update("XIN " * 80)
    assert a.cursor_index == 79


def test_no_single_word_jump_and_no_replaying_partials():
    a = follow("Hôm nay chúng ta và bạn đọc và bạn")
    a.process_asr_update("hôm nay")
    a.process_asr_update("hôm nay nói ngoài và")
    assert a.cursor_index == 1 and not a.on_script
    a.process_asr_update("hôm nay nói ngoài và bạn")
    assert a.cursor_index == 5 and a.on_script
    a.process_asr_update("hôm nay nói ngoài và bạn")
    assert a.cursor_index == 5
    a.process_asr_update("hôm nay nói ngoài và bạn đọc")
    assert a.cursor_index == 6


def test_vad_timeout_and_resume():
    a = follow("Xin chào thế giới")
    a.process_asr_update("xin", now=0)
    a.process_asr_update("xin", now=.58)
    assert a.on_script
    a.process_asr_update("xin", now=.62)
    assert not a.on_script and a.cursor_index == 0
    a.process_asr_update("xin chào", now=.8)
    assert a.on_script
    a.process_asr_update("xin chào", now=.9, vad_speech=False)
    assert not a.on_script and a.cursor_index == 1
    a.process_asr_update("xin chào tự do", now=1.1)
    assert not a.on_script and a.cursor_index == 1
    a.process_asr_update("xin chào tự do thế giới", now=1.3)
    assert a.on_script and a.cursor_index == 3


def test_rolling_speaking_rate_stays_smooth_and_bounded():
    a = follow("một hai ba bốn năm sáu bảy tám chín mười")
    a.process_asr_update("một", now=0.0)
    a.process_asr_update("một hai ba bốn", now=0.18)  # sudden 3-word burst
    assert 1.5 <= a.speaking_rate_sps <= 7.5
    for idx, words in enumerate(["một hai ba bốn năm", "một hai ba bốn năm sáu"], start=1):
        a.process_asr_update(words, now=0.18 + idx * 0.25)
    assert 1.5 <= a.speaking_rate_sps <= 7.5


def test_partial_revisions_and_jump_limit():
    a = follow("Xin chào thế giới")
    a.process_asr_update("XIN CH")
    a.process_asr_update("XIN CHÀO")
    assert a.cursor_index == 1
    a = follow("một " * 17 + "đoạn cuối")
    a.process_asr_update("đoạn cuối")
    assert a.cursor_index == -1


def test_long_pause_evicts_stale_rate_anchor():
    a = follow("một hai ba bốn năm sáu")
    a.process_asr_update("một", now=0.0)
    a.process_asr_update("một hai", now=0.25)
    a.process_asr_update("một hai ba", now=10.0)
    a.process_asr_update("một hai ba bốn", now=10.25)
    assert a.speaking_rate_sps >= 2.5


def test_shorter_revised_hypothesis_clamps_committed_len():
    a = follow("xin chào các bạn")
    a.process_asr_update("xin chào", now=0.0)
    assert a.cursor_index == 1
    a.process_asr_update("xin", now=0.1)
    a.process_asr_update("xin các bạn", now=0.3)
    assert a.cursor_index == 3 and a.on_script


def test_repeated_raw_text_fast_path_respects_vad_and_timeout():
    a = follow("xin chào")
    a.process_asr_update("Xin chào", vad_speech=True, now=0.0)
    assert a.cursor_index == 1 and a.on_script
    a.process_asr_update("Xin chào", vad_speech=False, now=0.1)
    assert not a.on_script and a.confidence == 0.0
    a.process_asr_update("Xin chào", vad_speech=True, now=0.7)
    assert not a.on_script


def test_brief_vad_dip_recovers_on_next_speech_frame_unless_adlib_or_timeout():
    a = follow("xin chào các bạn")
    a.process_asr_update("xin", vad_speech=True, now=0.0)
    assert a.on_script and a.confidence == 1.0
    # Brief consonant dip drops on_script immediately...
    a.process_asr_update("xin", vad_speech=False, now=0.05)
    assert not a.on_script and a.confidence == 0.0
    # ...and recovers as soon as vad_speech returns within < 0.60s.
    a.process_asr_update("xin", vad_speech=True, now=0.08)
    assert a.on_script and a.confidence == 1.0
    # An ad-lib word cancels recovery even when vad_speech is True.
    a.process_asr_update("xin ngoài", vad_speech=True, now=0.12)
    assert not a.on_script
    a.process_asr_update("xin ngoài", vad_speech=True, now=0.15)
    assert not a.on_script
    # A genuine >= 0.60s timeout also prevents recovery.
    a.process_asr_update("xin ngoài chào", vad_speech=True, now=0.20)
    assert a.on_script
    a.process_asr_update("xin ngoài chào", vad_speech=False, now=0.25)
    a.process_asr_update("xin ngoài chào", vad_speech=True, now=0.85)
    assert not a.on_script


def test_deep_recovery_across_large_gap_requires_three_consecutive_words():
    a = follow("một " * 25 + "đoạn cuối bài")
    a.process_asr_update("đoạn cuối")
    assert a.cursor_index == -1
    a.process_asr_update("đoạn cuối bài")
    assert a.cursor_index == 27 and a.on_script
