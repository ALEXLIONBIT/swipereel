"""Libreria di EFFETTI SONORI / MEME SOUND per i video (data/sfx): l'agente ne sceglie uno,
o lo scarica via yt-dlp dalla ricerca YouTube. Sono clip brevi (1-10s) da mixare sopra la musica."""
import glob, os, re, shutil, subprocess, threading, unicodedata

from store import DATA

LIB = os.path.join(DATA, "sfx")
os.makedirs(LIB, exist_ok=True)
EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".flac")
MAX_TRACKS = 80
_lock = threading.Lock()


def _clean(name, ext=None):
    name = os.path.basename(name or "")
    if ext and not os.path.splitext(name)[1]:
        name += ext
    name = re.sub(r'[\\/:*?"<>|]+', " ", name).strip(" .")
    return name[:120]


def tracks():
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(LIB, "*")) if p.lower().endswith(EXTS))


def path(name):
    p = os.path.join(LIB, os.path.basename(name or ""))
    return p if name and os.path.isfile(p) and p.lower().endswith(EXTS) else ""


def delete(name):
    p = path(name)
    if p:
        os.remove(p)
    return bool(p)


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def find(text):
    """Cerca nella libreria un effetto nominato nel testo (o simile). Ritorna il nome file o ''."""
    t = _norm(text)
    if not t:
        return ""
    for name in tracks():
        base = _norm(os.path.splitext(name)[0])
        if base and (base in t or t in base):
            return name
    tt = set(t.split())
    best, score = "", 0.0
    for name in tracks():
        words = set(_norm(os.path.splitext(name)[0]).split())
        if not words:
            continue
        s = len(words & tt) / len(words)
        if s > score:
            best, score = name, s
    return best if score >= 0.7 else ""


def add_file(src, name=None):
    """Aggiunge un file audio esistente alla libreria SFX. Ritorna il nome file salvato."""
    dst_name = _clean(name or os.path.basename(src))
    ext = os.path.splitext(dst_name)[1].lower()
    if ext not in EXTS:
        raise ValueError("formato audio non supportato (" + ", ".join(e.lstrip(".") for e in EXTS) + ")")
    if len(tracks()) >= MAX_TRACKS and dst_name not in tracks():
        raise RuntimeError(f"libreria SFX piena ({MAX_TRACKS}): cancellane qualcuna")
    dst = os.path.join(LIB, dst_name)
    if os.path.abspath(src) != os.path.abspath(dst):
        shutil.copyfile(src, dst)
    return dst_name


def _ytdlp_search(query, outtmpl, timeout=60):
    """Cerca su YouTube e scarica solo l'audio del primo risultato sotto i 2 minuti (salta mix/playlist lunghi)."""
    cmd = ["yt-dlp", "--no-warnings", "--no-playlist", "-x", "--audio-format", "mp3", "--audio-quality", "5",
           "--match-filter", "duration < 120", "--max-filesize", "10M", "--max-downloads", "1",
           "-o", outtmpl, f"ytsearch5:{query} sound effect meme"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def download(query, timeout=60):
    """Scarica solo l'audio dalla ricerca YouTube (yt-dlp) nella libreria SFX. Ritorna il nome file o ''. """
    query = (query or "").strip()
    if not query:
        return ""
    with _lock:
        before = set(tracks())
        if len(before) >= MAX_TRACKS:
            raise RuntimeError(f"libreria SFX piena ({MAX_TRACKS}): cancellane qualcuna")
        out = os.path.join(LIB, "%(title).80s.%(ext)s")
        r = _ytdlp_search(query, out, timeout)
        new = [t for t in tracks() if t not in before]
        if not new:
            last = next((l.strip() for l in reversed(r.stderr.splitlines()) if l.strip()), "yt-dlp fallito")
            raise RuntimeError(last[-160:])
        return new[0]


def resolve(name="", query=""):
    """File dell'effetto sonoro da usare: libreria se c'è, altrimenti lo scarica dalla query."""
    n = os.path.basename(name or "")
    if path(n):
        return path(n)
    q = (query or "").strip() or (name or "").strip()
    if not q:
        return ""
    hit = find(q)
    if hit:
        return path(hit)
    return path(download(q))


# Effetti famosi predefiniti che l'agente può usare direttamente
FAMOUS_SFX = {
    "bruh": "bruh sound effect",
    "vine boom": "vine boom sound effect",
    "patrick star": "patrick star sound effect coniglio patrick",
    "coniglio patrick": "patrick star sound effect coniglio patrick",
    "spongebob dolphin": "spongebob dolphin noise",
    "roblox oof": "roblox oof sound effect",
    "minecraft hurt": "minecraft hurt sound",
    "mario coin": "mario coin sound effect",
    "mario jump": "mario jump sound effect",
    "zelda secret": "zelda secret sound effect",
    "windows error": "windows xp error sound",
    "discord notification": "discord notification sound",
    "iphone notification": "iphone notification sound",
    "skull trumpet": "skull trumpet sound effect meme",
    "thomas train": "thomas the train sound effect",
    "gta wasted": "gta wasted sound effect",
    "anime wow": "anime wow sound effect",
    "record scratch": "record scratch sound effect",
    "sad trombone": "sad trombone sound effect",
    "rimshot": "rimshot drum sound effect",
}
