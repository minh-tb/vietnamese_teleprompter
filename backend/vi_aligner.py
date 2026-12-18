"""Forward-only alignment of cumulative Vietnamese ASR hypotheses."""

import re
import time
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from .vi_numbers import PUNCTUATION, expand_token_spoken_variants

TONES = frozenset("\u0300\u0301\u0303\u0309\u0323")
ONSETS = {"ngh": "ng", "gh": "g", "gi": "z", "tr": "ch", "d": "z",
          "r": "z", "x": "s", "k": "c", "q": "c"}


@lru_cache(maxsize=8192)
def _forms(word):
    exact = unicodedata.normalize("NFC", word.lower())
    plain = unicodedata.normalize("NFC", "".join(
        ch for ch in unicodedata.normalize("NFD", exact) if ch not in TONES))
    sound = plain.replace("y", "i")
    for onset, replacement in ONSETS.items():
        if sound.startswith(onset) and sound != "gi":
            sound = replacement + sound[len(onset):]
            break
    if sound.endswith("ng"):
        sound = sound[:-1]
    elif sound.endswith("c"):
        sound = sound[:-1] + "t"
    return exact, plain, sound


def syllable_similarity(a: str, b: str) -> float:
    left, right = _forms(a), _forms(b)
    for x, y, score in zip(left, right, (1.0, .84, .72)):
        if x == y:
            return score
    return 0.0


@dataclass(slots=True)
class ScriptToken:
    index: int
    raw: str
    space: str
    variants: list[list[str]]
    is_foreign_or_oov: bool

    def public(self):
        return {"index": self.index, "raw": self.raw, "space": self.space,
                "is_punctuation": not self.variants,
                "is_foreign_or_oov": self.is_foreign_or_oov,
                "syllable_count": len(self.variants[0]) if self.variants else 0}


def tokenize(text: str) -> list[ScriptToken]:
    tokens = []
    end = 0
    for match in re.finditer(r"\S+", text):
        raw = match.group()
        tokens.append(ScriptToken(len(tokens), raw, text[end:match.start()],
                                  *expand_token_spoken_variants(raw)))
        end = match.end()
    return tokens


def token_payload(tokens):
    count = sum(bool(t.variants) for t in tokens)
    public = [t.public() for t in tokens]
    return {"tokens": public, "stats": {
        "word_count": count, "syllable_count": sum(t["syllable_count"] for t in public),
        "estimated_seconds_at_150wpm": count * 60 / 150,
    }}


class VietnameseAligner:
    def __init__(self):
        self.tokens = []
        self.reset()

    def load_script(self, text: str):
        self.tokens = tokenize(text)
        self.reset()

    def _next(self, index):
        index += 1
        while index < len(self.tokens) and not self.tokens[index].variants:
            index += 1
        return index if index < len(self.tokens) else None

    @property
    def active_index(self):
        return self._next(self.cursor_index)

    def _advance(self, index):
        self.cursor_index = index
        if index >= 0:
            following = self._next(index)
            self.cursor_index = (len(self.tokens) if following is None else following) - 1

    def reset_asr_history(self):
        self._active_segment_id = None
        self._committed_asr_len = 0
        self._last_words = []
        self._last_match = None
        self._rate_events: list[tuple[float, int]] = []
        self.speaking_rate_sps = 0.0
        self.on_script = False
        self.confidence = 0.0

    def seek(self, token_index: int):
        self._advance(max(-1, min(token_index, len(self.tokens) - 1)))
        self.reset_asr_history()

    def reset(self):
        self.seek(-1)

    def _read(self, index, words, pos):
        """Best complete reading and whether the ASR ends mid-reading."""
        best = (0, 0.0)
        partial = False
        for variant in self.tokens[index].variants:
            total = 0.0
            for offset, syllable in enumerate(variant):
                if pos + offset >= len(words):
                    partial = True
                    break
                similarity = syllable_similarity(syllable, words[pos + offset])
                if similarity < .72:
                    break
                total += similarity
            else:
                best = max(best, (len(variant), total / len(variant)))
        return *best, partial

    def _locate(self, words, pos):
        """Prefer direct matches, then nearby OOV bridges and corroborated jumps."""
        index = self.active_index
        if index is None:
            return None
        all_foreign = True
        for gap in range(17):
            token = self.tokens[index]
            length, score, partial = self._read(index, words, pos)
            if not gap and partial and not length:
                return index, 0, .72
            if length:
                if not gap:
                    return index, length, score
                bridge = all_foreign and not token.is_foreign_or_oov
                if bridge and gap == 1 and score >= .84:
                    return index, length, score
                if bridge and gap == 2 and pos > self._committed_asr_len and score == 1:
                    return index, length, score

                # Require a second syllable before jumping. Consume both anchors together.
                last, count, average = index, length, score
                following = self._next(index)
                if length == 1 and following is not None and pos + length < len(words):
                    n, s, _ = self._read(following, words, pos + length)
                    if n:
                        count += n
                        last = following
                        average = (score + n * s) / count
                if count >= 2 and (average - .012 * gap >= .80 or
                                   (bridge and gap == 2 and average >= .82)):
                    return last, count, average
            all_foreign = all_foreign and token.is_foreign_or_oov
            index = self._next(index)
            if index is None:
                break
        return None

    def _consume(self, words):
        # Keep incomplete readings available for revisions and phrase jumps.
        matched = 0
        pos = self._committed_asr_len
        self.on_script = False
        while pos < len(words) and self.active_index is not None:
            result = self._locate(words, pos)
            if result is None:
                pos += 1
                self.on_script = False
                continue
            index, length, self.confidence = result
            self.on_script = True
            if not length:
                break
            self._advance(index)
            matched += length
            pos += length
            self._committed_asr_len = pos
        return matched

    def process_asr_update(self, text: str, segment_id: int = 0,
                           is_endpoint: bool = False, vad_speech: bool = True,
                           now: float | None = None):
        now = time.monotonic() if now is None else now
        if segment_id != self._active_segment_id:
            self._active_segment_id = segment_id
            self._committed_asr_len = 0
            self._last_words = []
            self.on_script = False

        words = [w for raw in unicodedata.normalize("NFC", text.lower()).split()
                 if (w := raw.strip(PUNCTUATION))]
        # Zipformer may finish a word after its audio has gone quiet. VAD
        # controls scrolling, never whether a new hypothesis is consumed.
        matched = 0
        if words != self._last_words:
            self._last_words = words
            matched = self._consume(words)
            if matched or (vad_speech and self.on_script):
                if matched:
                    self._rate_events.append((now, matched))
                    cutoff = now - 2.5
                    while len(self._rate_events) > 2 and self._rate_events[0][0] < cutoff:
                        self._rate_events.pop(0)
                    if len(self._rate_events) >= 2:
                        span = self._rate_events[-1][0] - self._rate_events[0][0]
                        if span >= .15:
                            total = sum(count for _, count in self._rate_events[1:])
                            window_rate = max(1.5, min(7.5, total / span))
                            self.speaking_rate_sps = (
                                .65 * self.speaking_rate_sps + .35 * window_rate
                                if self.speaking_rate_sps else window_rate
                            )
                self._last_match = now

        if (is_endpoint or (not vad_speech and not matched) or self._last_match is None
                or now - self._last_match >= .60):
            self.on_script = False
        if not self.on_script:
            self.confidence = 0.0
        return self.state()

    def state(self):
        return {"cursor_index": self.cursor_index, "active_index": self.active_index,
                "on_script": self.on_script, "confidence": self.confidence,
                "speaking_rate_sps": self.speaking_rate_sps}
