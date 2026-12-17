import numpy as np
import pytest

from backend.asr_engine import StreamingASRSession, load_recognizer


def test_real_zipformer_decode_endpoint_and_hard_reset():
    session = StreamingASRSession(load_recognizer())
    for _ in range(100):
        segment, text, endpoint, rms, speech = session.accept_pcm16(bytes(1024))
        assert isinstance(text, str) and rms == 0 and not speech
        if endpoint:
            break
    assert endpoint and session.segment_id == segment + 1
    previous = session.stream
    session.hard_reset()
    assert session.stream is not previous and session.segment_id == segment + 2
    frame = np.full(512, -16384, dtype="<i2").tobytes()
    new_segment, _, _, rms, speech = session.accept_pcm16(frame)
    assert new_segment == segment + 2 and speech and rms == pytest.approx(.5)
    # Adjacent PCM16 levels straddling 0.004 RMS.
    for level, expected in [(131, False), (132, True)]:
        quiet = np.full(512, level, dtype="<i2").tobytes()
        _, _, _, rms, speech = session.accept_pcm16(quiet)
        assert rms == pytest.approx(level / 32768) and speech is expected
    with pytest.raises(ValueError):
        session.accept_pcm16(b"x")
