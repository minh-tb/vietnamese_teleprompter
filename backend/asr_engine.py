"""Local recognizer shared by independent, short-lived streaming sessions."""

from pathlib import Path

import numpy as np
import sherpa_onnx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = PROJECT_ROOT / "models" / "vi-streaming-zipformer"


def load_recognizer(model_dir: Path = MODEL_DIR):
    for filename in ("tokens.txt", "encoder.onnx", "decoder.onnx", "joiner.onnx"):
        if not (model_dir / filename).is_file():
            raise FileNotFoundError(f"Missing {filename}. Run setup.bat first.")
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(model_dir / "tokens.txt"),
        encoder=str(model_dir / "encoder.onnx"),
        decoder=str(model_dir / "decoder.onnx"),
        joiner=str(model_dir / "joiner.onnx"),
        num_threads=2,
        sample_rate=16000,
        feature_dim=80,
        blank_penalty=0.5,
        decoding_method="greedy_search",
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=3.0,
        rule2_min_trailing_silence=2.0,
        rule3_min_utterance_length=15.0,
    )


class StreamingASRSession:
    STAGGER_PADS = (0, 1707, 3413)  # 0ms, 106.7ms, 213.3ms at 16kHz

    def __init__(self, recognizer):
        self.recognizer = recognizer
        self.streams = self._new_streams()
        self.stream = self.streams[0]
        self.segment_id = 0
        self._best_words: list[str] = []
        self._best_text = ""

    def _new_streams(self):
        streams = []
        for pad in self.STAGGER_PADS:
            stream = self.recognizer.create_stream()
            if pad:
                stream.accept_waveform(16000, np.zeros(pad, dtype=np.float32))
            streams.append(stream)
        return streams

    def _reset_streams(self):
        for stream in self.streams:
            self.recognizer.reset(stream)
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
        samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(samples * samples)))
        for stream in self.streams:
            stream.accept_waveform(16000, samples)
            decoded = False
            while self.recognizer.is_ready(stream):
                self.recognizer.decode_stream(stream)
                decoded = True
            if decoded:
                result = self.recognizer.get_result(stream)
                text = result if isinstance(result, str) else result.text
                self._merge_hypothesis(text)
        endpoint = self.recognizer.is_endpoint(self.streams[0])
        segment = self.segment_id
        out_text = self._best_text
        if endpoint:
            self._reset_streams()
        return segment, out_text, endpoint, rms, rms >= 0.004
