"""Trascrizione dei vocali (motivo del voto) con faster-whisper su CPU: non tocca la VRAM di LTX."""
import threading

_model = None
_lock = threading.Lock()


def transcribe(path):
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel("small", device="cpu", compute_type="int8")   # gia' scaricato in ~/.cache/huggingface
        segs, _ = _model.transcribe(path, language="it", vad_filter=True, beam_size=1)
        return " ".join(s.text.strip() for s in segs).strip()
