import numpy as np
import pytest

from backend.asr_engine import StreamingASRSession, load_recognizer


def test_real_zipformer_decode_endpoint_and_hard_reset():
    session = StreamingASRSession(load_recognizer())
    assert len(session.streams) == 3
    for _ in range(140):
        segment, text, endpoint, rms, speech = session.accept_pcm16(bytes(1024))
        assert isinstance(text, str) and rms == 0 and not speech
        if endpoint:
            break
    assert endpoint and session.segment_id == segment + 1
    previous = session.stream
    session.hard_reset()
    assert session.stream is not previous and session.segment_id == segment + 2
    frame = np.full(256, -16384, dtype="<i2").tobytes()
    new_segment, _, _, rms, speech = session.accept_pcm16(frame)
    assert new_segment == segment + 2 and speech and rms == pytest.approx(.5)
    # Adjacent PCM16 levels straddling 0.004 RMS.
    for level, expected in [(131, False), (132, True)]:
        quiet = np.full(256, level, dtype="<i2").tobytes()
        _, _, _, rms, speech = session.accept_pcm16(quiet)
        assert rms == pytest.approx(level / 32768) and speech is expected
    with pytest.raises(ValueError):
        session.accept_pcm16(b"x")
    assert [0 if p is None else len(p) for p in session._ZERO_PADS] == list(session.STAGGER_PADS)


def test_staggered_cadence_and_monotonic_merge():
    session = StreamingASRSession(load_recognizer())
    decode_steps_ms = []
    for i in range(1, 50):
        t_ms = i * 16
        chunk = np.zeros(256, dtype=np.float32)
        for s in session.streams:
            s.accept_waveform(16000, chunk)
            if session.recognizer.is_ready(s):
                while session.recognizer.is_ready(s):
                    session.recognizer.decode_stream(s)
                decode_steps_ms.append(t_ms)
    assert decode_steps_ms[0] <= 272
    gaps = [b - a for a, b in zip(decode_steps_ms, decode_steps_ms[1:])]
    assert all(gap <= 128 for gap in gaps)

    session._merge_hypothesis("XIN CHÀO")
    assert session._best_text == "XIN CHÀO"
    session._merge_hypothesis("XIN")  # Shorter hypothesis from another stream cannot regress.
    assert session._best_text == "XIN CHÀO"
    session._merge_hypothesis("XIN CHÀO BẠN")
    assert session._best_text == "XIN CHÀO BẠN"
