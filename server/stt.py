"""Trascrizione dei vocali (motivo del voto) con faster-whisper su CPU: non tocca la VRAM di LTX."""
import subprocess
import threading

import numpy as np

_model = None
_lock = threading.Lock()


def _decode(path):
    """Audio -> campioni float32 mono 16 kHz con ffmpeg: il lettore di faster-whisper (PyAV) non va con av 19."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True, timeout=120).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def transcribe(path):
    global _model
    audio = _decode(path)
    if audio.size == 0:
        return ""
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel("small", device="cpu", compute_type="int8")   # gia' scaricato in ~/.cache/huggingface
        segs, _ = _model.transcribe(audio, language="it", vad_filter=True, beam_size=1)
        return " ".join(s.text.strip() for s in segs).strip()
