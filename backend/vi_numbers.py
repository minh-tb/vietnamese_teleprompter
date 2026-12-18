"""Pronunciations for a single whitespace-delimited script token."""

import re
import unicodedata
from itertools import product

DIGITS = "không một hai ba bốn năm sáu bảy tám chín".split()
SCALES = ("", "nghìn", "triệu", "tỷ")
PUNCTUATION = """.,!?;:"'()[]{}“”‘’—–-…•"""
LOANS = {
    "ai": ("ây ai", "ây i", "a i"),
    "ceo": ("xi i ô", "si i ô", "xê e ô"),
    "kpi": ("cây pi ai", "kây pi ai", "ca pê i"),
    "kol": ("cây ô eo", "ca ô lờ", "côn"),
    "ok": ("ô kê", "ô cây", "ô kây"),
    "video": ("vi đê ô", "vi đi ô", "vi deo"),
    "online": ("on lai", "ôn lai"),
    "offline": ("óp lai", "ốp lai", "óp phờ lai"),
    "livestream": ("lai strim", "lai sờ trim", "lai chim", "lai sờ chim"),
    "marketing": ("ma két ting", "mác két ting", "ma kéc tinh", "mác kẹt ting"),
}
CLUSTERS = re.compile("st|str|rk|kt|sh|bl|cl|fl|pl|br|cr|dr|fr|gr|pr|ck|tion|ment|ing|[fjwz]")
_NUM_RE = re.compile(r"(\d{1,12})(?:([.,/])(\d{1,12}))?(%)?")
_ACRONYM_RE = re.compile(r"(?=.*[A-Z])[A-Z0-9]{2,6}")
_ASCII_LONG_RE = re.compile(r"[a-z]{6,}")


def _group(value: int, pad: bool, short: bool, south: bool) -> list[str]:
    hundreds, rest = divmod(value, 100)
    tens, units = divmod(rest, 10)
    words = [DIGITS[hundreds], "trăm"] if hundreds or pad else []
    if tens >= 2:
        words.append(DIGITS[tens])
        if not short:
            words.append("mươi")
    elif tens:
        words.append("mười")
    elif words and units:
        words.append("lẻ" if south else "linh")
    if units:
        if tens >= 2 and units == 1:
            words.append("mốt")
        elif tens and units == 5:
            words.append("lăm")
        elif tens >= 2 and units == 4 and short:
            words.append("tư")
        else:
            words.append(DIGITS[units])
    return words


def verbalize_number_vi(n: int) -> list[list[str]]:
    if not 0 <= n < 10**12:
        raise ValueError("Expected a non-negative integer below one trillion")
    if not n:
        return [["không"]]
    orig = n
    groups = []
    while n:
        n, group = divmod(n, 1000)
        groups.append(group)

    # Keep a consistent dialect across groups to bound expansion for large numbers.
    variants = []
    for south, short, full in product((False, True), (False, True), (True, False)):
        words = []
        for rank in reversed(range(len(groups))):
            value = groups[rank]
            if value:
                words.extend(_group(value, bool(words) and full, short, south))
                if rank:
                    words.append("ngàn" if rank == 1 and south else SCALES[rank])
        if words not in variants:
            variants.append(words)
    if 1000 <= orig <= 2999:
        digits_form = [DIGITS[int(d)] for d in str(orig)]
        if digits_form not in variants:
            variants.append(digits_form)
        if (orig // 100) % 10 == 0 and orig % 100 >= 20:
            mixed_form = [DIGITS[orig // 1000], "không", *_group(orig % 100, False, False, False)]
            if mixed_form not in variants:
                variants.append(mixed_form)
    return variants


def expand_token_spoken_variants(raw_token: str) -> tuple[list[list[str]], bool]:
    raw = unicodedata.normalize("NFC", raw_token).strip().strip(PUNCTUATION)
    if not raw:
        return [], False
    match = _NUM_RE.fullmatch(raw)
    if match:
        whole, separator, rest, percent = match.groups()
        variants = verbalize_number_vi(int(whole))
        if separator:
            if separator == "/":
                links = ("tháng", "phần")
                tails = verbalize_number_vi(int(rest))
            else:
                links = ("phẩy", "chấm")
                tails = [[DIGITS[int(d)] for d in rest]]
                if len(rest) > 1 and not rest.startswith("0"):
                    tails += verbalize_number_vi(int(rest))
            variants = [a + [link] + b for a, link, b in product(variants, links, tails)]
        if percent:
            variants = [v + ["phần", "trăm"] for v in variants]
        return variants, False

    word = raw.lower()
    # Lowercase "ai" is also a very common Vietnamese pronoun.
    loans = LOANS.get(word, ()) if word != "ai" or raw == "AI" else ()
    foreign = bool(loans or _ACRONYM_RE.fullmatch(raw)
                   or CLUSTERS.search(word) or _ASCII_LONG_RE.fullmatch(word))
    return [[word], *(s.split() for s in loans)], foreign
