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
        blank_penalty=0.25,
        decoding_method="greedy_search",
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=1.4,
        rule2_min_trailing_silence=0.8,
        rule3_min_utterance_length=15.0,
    )


class StreamingASRSession:
    def __init__(self, recognizer):
        self.recognizer = recognizer
        self.stream = recognizer.create_stream()
        self.segment_id = 0

    def hard_reset(self):
        self.recognizer.reset(self.stream)
        self.stream = self.recognizer.create_stream()
        self.segment_id += 1

    def accept_pcm16(self, pcm_bytes: bytes) -> tuple[int, str, bool, float, bool]:
        if not pcm_bytes or len(pcm_bytes) % 2:
            raise ValueError("Expected whole PCM16 samples")
        samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(samples * samples)))
        self.stream.accept_waveform(16000, samples)
        while self.recognizer.is_ready(self.stream):
            self.recognizer.decode_stream(self.stream)
        result = self.recognizer.get_result(self.stream)
        text = result if isinstance(result, str) else result.text
        endpoint = self.recognizer.is_endpoint(self.stream)
        segment = self.segment_id
        if endpoint:
            self.recognizer.reset(self.stream)
            self.segment_id += 1
        return segment, text, endpoint, rms, rms >= 0.004
