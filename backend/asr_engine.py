"""Local recognizer shared by independent, short-lived streaming sessions."""

from pathlib import Path

import numpy as np
import sherpa_onnx

from .paths import model_dir

MODEL_DIR = model_dir()


def load_recognizer(model_dir_path: Path | None = None):
    target_dir = model_dir() if model_dir_path is None else model_dir_path
    for filename in ("tokens.txt", "encoder.onnx", "decoder.onnx", "joiner.onnx"):
        if not (target_dir / filename).is_file():
            raise FileNotFoundError(
                f"Missing {filename}. Run setup.bat (Windows) or ./setup.sh (macOS/Linux) first."
            )
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(target_dir / "tokens.txt"),
        encoder=str(target_dir / "encoder.onnx"),
        decoder=str(target_dir / "decoder.onnx"),
        joiner=str(target_dir / "joiner.onnx"),
        num_threads=2,
        sample_rate=16000,
        feature_dim=80,
        blank_penalty=0.5,
        decoding_method="greedy_search",
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=3.0,
        rule2_min_trailing_silence=2.0,
        rule3_min_utterance_length=30.0,
    )


class StreamingASRSession:
    STAGGER_PADS = (0, 1707, 3413)  # 0ms, 106.7ms, 213.3ms at 16kHz
    _ZERO_PADS = tuple(np.zeros(pad, dtype=np.float32) if pad else None for pad in STAGGER_PADS)

    def __init__(self, recognizer):
        self.recognizer = recognizer
        self.streams = self._new_streams()
        self.stream = self.streams[0]
        self.segment_id = 0
        self._best_words: list[str] = []
        self._best_text = ""

    def _new_streams(self):
        streams = []
        for pad_buf in self._ZERO_PADS:
            stream = self.recognizer.create_stream()
            if pad_buf is not None:
                stream.accept_waveform(16000, pad_buf)
            streams.append(stream)
        return streams

    def _reset_streams(self):
        self.streams = self._new_streams()
        self.stream = self.streams[0]
        self._best_words = []
        self._best_text = ""
        self.segment_id += 1

    def hard_reset(self):
        self._reset_streams()

    def _merge_hypothesis(self, text: str) -> None:
        words = text.lower().split()
        if not words:
            return
        if len(words) > len(self._best_words):
            self._best_words = words
            self._best_text = text
        elif (
            len(words) == len(self._best_words)
            and words[:-1] == self._best_words[:-1]
            and len(words[-1]) > len(self._best_words[-1])
        ):
            self._best_words = words
            self._best_text = text

    def accept_pcm16(self, pcm_bytes: bytes) -> tuple[int, str, bool, float, bool]:
        if not pcm_bytes or len(pcm_bytes) % 2:
            raise ValueError("Expected whole PCM16 samples")
        samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32)
        np.multiply(samples, 1.0 / 32768.0, out=samples)
        rms = float(np.sqrt(np.dot(samples, samples) / samples.size))
        for stream in self.streams:
            stream.accept_waveform(16000, samples)
        decoded = [False] * len(self.streams)
        while True:
            ready = [i for i, s in enumerate(self.streams) if self.recognizer.is_ready(s)]
            if not ready:
                break
            if len(ready) > 1 and hasattr(self.recognizer, "decode_streams"):
                self.recognizer.decode_streams([self.streams[i] for i in ready])
            else:
                for i in ready:
                    self.recognizer.decode_stream(self.streams[i])
            for i in ready:
                decoded[i] = True
        for i, was_decoded in enumerate(decoded):
            if was_decoded:
                result = self.recognizer.get_result(self.streams[i])
                text = result if isinstance(result, str) else result.text
                self._merge_hypothesis(text)
        endpoint = self.recognizer.is_endpoint(self.streams[0])
        segment = self.segment_id
        out_text = self._best_text
        if endpoint:
            self._reset_streams()
        return segment, out_text, endpoint, rms, rms >= 0.004
