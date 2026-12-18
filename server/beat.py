"""Anteprima del ritmo di un trend: loop di 4 battute sintetizzato (kick, rullante, hi-hat, basso, arpeggio) col genere e il tempo
della scheda. NON e' la canzone originale (diritti d'autore): serve a farti sentire stile e velocita'."""
import wave
import numpy as np

SR = 22050
GENRES = ("phonk", "funk", "trap", "house", "pop", "afrobeat", "reggaeton", "hiphop", "lofi")
KEYWORDS = [("phonk", "phonk"), ("funk", "funk"), ("drill", "trap"), ("trap", "trap"), ("house", "house"), ("edm", "house"),
            ("techno", "house"), ("afro", "afrobeat"), ("amapiano", "afrobeat"), ("reggaeton", "reggaeton"),
            ("dembow", "reggaeton"), ("lo-fi", "lofi"), ("lofi", "lofi"), ("hip", "hiphop"), ("boom", "hiphop"),
            ("pop", "pop"), ("slowed", "phonk"), ("sped", "pop")]


def infer(title, desc, genre=None, bpm=None, kind="trend"):
    text = f"{title} {desc}".lower()
    g = genre if genre in GENRES else next((v for k, v in KEYWORDS if k in text), "pop" if kind == "music" else "hiphop")
    if not bpm:
        import re
        m = re.search(r"(\d{2,3})\s*bpm", text)
        bpm = int(m.group(1)) if m else {"phonk": 130, "funk": 130, "trap": 140, "house": 124, "pop": 120, "afrobeat": 108,
                                         "reggaeton": 96, "hiphop": 92, "lofi": 78}[g]
    return g, int(min(max(bpm, 70), 170))


def _env(n, decay):
    return np.exp(-np.arange(n) / (decay * SR))


def _kick(n=int(0.28 * SR)):
    t = np.arange(n) / SR
    f = 45 + 110 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.09)


def _noise(rng, n, decay, hp=True):
    x = rng.standard_normal(n)
    if hp:
        x = np.diff(x, prepend=0)
    return x * _env(n, decay)


def _tone(freq, n, decay, shape="sine"):
    t = np.arange(n) / SR
    ph = 2 * np.pi * freq * t
    w = np.sin(ph) if shape == "sine" else (np.sign(np.sin(ph)) * 0.5 if shape == "square" else 2 * ((freq * t) % 1) - 1)
    return w * _env(n, decay)


def render(genre, bpm, out_path, bars=4):
    rng = np.random.default_rng(7)
    step = 60.0 / bpm / 4                                # una semicroma
    spb = int(round(step * 16 * SR))
    total = spb * bars
    mix = np.zeros(total + SR)

    def put(pos, snd, gain=1.0):
        pos = int(pos)
        if pos < len(mix):
            end = min(len(mix), pos + len(snd))
            mix[pos:end] += snd[:end - pos] * gain

    kinds = {  # passo (0-15) in cui suona ogni strumento
        "phonk":    dict(k=[0, 3, 8, 10], s=[4, 12], h=list(range(0, 16, 2)), cow=[0, 3, 6, 10, 12], bass=[0, 3, 8, 10]),
        "funk":     dict(k=[0, 3, 6, 10, 12], s=[4, 12], h=list(range(0, 16, 2)), cow=[0, 2, 6, 10, 14], bass=[0, 3, 6, 10]),
        "trap":     dict(k=[0, 7, 10], s=[8], h=list(range(16)), cow=[], bass=[0, 7, 10]),
        "house":    dict(k=[0, 4, 8, 12], s=[4, 12], h=[2, 6, 10, 14], cow=[], bass=[2, 6, 10, 14]),
        "pop":      dict(k=[0, 4, 8, 12], s=[4, 12], h=list(range(0, 16, 2)), cow=[], bass=[0, 6, 8, 14]),
        "afrobeat": dict(k=[0, 6, 10], s=[4, 12], h=list(range(0, 16, 2)), cow=[3, 7, 11], bass=[0, 6, 10]),
        "reggaeton": dict(k=[0, 4, 8, 12], s=[3, 6, 11, 14], h=[2, 6, 10, 14], cow=[], bass=[0, 6, 8, 14]),
        "hiphop":   dict(k=[0, 7, 10], s=[4, 12], h=list(range(0, 16, 2)), cow=[], bass=[0, 7, 10]),
        "lofi":     dict(k=[0, 10], s=[4, 12], h=list(range(0, 16, 4)), cow=[], bass=[0, 10]),
    }[genre]
    root = {"phonk": 43.65, "funk": 43.65, "trap": 46.25, "house": 55.0, "pop": 55.0, "afrobeat": 49.0, "reggaeton": 55.0, "hiphop": 49.0, "lofi": 55.0}[genre]
    scale = [1, 1.2, 1.333, 1.5, 1.8]                    # pentatonica minore sopra la tonica
    kick, melo_shape = _kick(), ("square" if genre in ("phonk", "funk", "pop", "house") else "saw")
    for b in range(bars):
        base = b * spb
        degree = [0, 0, 3, 2][b % 4]                     # piccola progressione
        for i in range(16):
            pos = base + i * step * SR
            if i in kinds["k"]:
                put(pos, kick, 0.9)
            if i in kinds["s"]:
                put(pos, _noise(rng, int(0.16 * SR), 0.05, True) * 0.5 + _tone(190, int(0.16 * SR), 0.04) * 0.3, 0.8)
            if i in kinds["h"]:
                put(pos, _noise(rng, int(0.05 * SR), 0.012), 0.22 if i % 4 else 0.32)
            if i in kinds["cow"]:
                put(pos, (_tone(540, int(0.14 * SR), 0.05, "square") + _tone(810, int(0.14 * SR), 0.05, "square")) * 0.18)
            if i in kinds["bass"]:
                f = root * 2 * scale[degree]
                put(pos, _tone(f, int(0.30 * SR), 0.14) * 0.7, 1.0)
            if genre != "lofi" or i % 2 == 0:            # arpeggio melodico
                f = root * 8 * scale[(i * 3 + degree + b) % 5]
                put(pos, _tone(f, int(0.11 * SR), 0.045, melo_shape), 0.16 if genre != "lofi" else 0.1)
    loop = mix[:total].copy()
    loop[:200] *= np.linspace(0, 1, 200)
    loop /= max(1e-6, np.abs(loop).max()) * 1.05
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((loop * 32000).astype(np.int16).tobytes())
    return out_path
