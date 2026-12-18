import pytest

from backend.vi_numbers import expand_token_spoken_variants, verbalize_number_vi


@pytest.mark.parametrize(("number", "reading"), [
    (0, "không"), (15, "mười lăm"), (21, "hai mươi mốt"), (21, "hai mốt"),
    (105, "một trăm linh năm"), (105, "một trăm lẻ năm"),
    (2026, "hai nghìn không trăm hai mươi sáu"),
    (2026, "hai ngàn không trăm hai sáu"),
    (2026, "hai ngàn hai sáu"),
    (2026, "hai không hai sáu"),
    (2026, "hai không hai mươi sáu"),
    (1_000_000_000, "một tỷ"),
    (2_015_000, "hai triệu không trăm mười lăm nghìn"),
])
def test_readings(number, reading):
    assert reading.split() in verbalize_number_vi(number)


@pytest.mark.parametrize(("raw", "spoken"), [
    ("“100%!”", "một trăm phần trăm"), ("3,5%", "ba phẩy năm phần trăm"),
    ("3.5%", "ba chấm năm phần trăm"), ("0.05", "không phẩy không năm"),
    ("15/12", "mười lăm tháng mười hai"), ("15/12", "mười lăm phần mười hai"),
])
def test_forms(raw, spoken):
    variants, foreign = expand_token_spoken_variants(raw)
    assert not foreign
    assert spoken.split() in variants


@pytest.mark.parametrize("raw", [
    "AI", "CEO", "KPI", "KOL", "OK", "video", "Online", "offline", "livestream", "Marketing",
    "TV1", "foo", "job", "web", "zone", "street", "blog", "pack", "Content",
])
def test_foreign(raw):
    variants, foreign = expand_token_spoken_variants(raw)
    assert foreign and [raw.lower()] in variants


def test_loanword_pronunciation_and_punctuation():
    assert ["ây", "ai"] in expand_token_spoken_variants("(AI)")[0]
    assert expand_token_spoken_variants("“—…”") == ([], False)
    assert expand_token_spoken_variants("được,") == ([["được"]], False)
