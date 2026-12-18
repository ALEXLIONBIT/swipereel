"""Libreria di canzoni VERE per i video (data/music): l'agente ne sceglie una, o la scarica via yt-dlp dalla ricerca YouTube."""
import glob, os, re, shutil, subprocess, threading, unicodedata

from store import DATA

LIB = os.path.join(DATA, "music")
os.makedirs(LIB, exist_ok=True)
PREV = os.path.join(DATA, "previews")      # anteprime dei trend musicali (non occupano la libreria)
os.makedirs(PREV, exist_ok=True)
EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".flac")
MAX_TRACKS = 80
_lock = threading.Lock()
_prev_lock = threading.Lock()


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
    """Cerca nella libreria una canzone nominata nel testo (o simile). Ritorna il nome file o ''."""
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
    return best if score >= 0.75 else ""


def add_file(src, name=None):
    """Aggiunge un file audio gia' esistente alla libreria. Ritorna il nome file salvato."""
    dst_name = _clean(name or os.path.basename(src))
    ext = os.path.splitext(dst_name)[1].lower()
    if ext not in EXTS:
        raise ValueError("formato audio non supportato (" + ", ".join(e.lstrip(".") for e in EXTS) + ")")
    if len(tracks()) >= MAX_TRACKS and dst_name not in tracks():
        raise RuntimeError(f"libreria piena ({MAX_TRACKS} canzoni): cancellane qualcuna")
    dst = os.path.join(LIB, dst_name)
    if os.path.abspath(src) != os.path.abspath(dst):
        shutil.copyfile(src, dst)
    return dst_name


def _ytdlp_search(query, outtmpl, timeout=150):
    """Cerca su YouTube e scarica solo l'audio del primo risultato sotto gli 8 minuti (salta mix/playlist lunghi)."""
    cmd = ["yt-dlp", "--no-warnings", "--no-playlist", "-x", "--audio-format", "mp3", "--audio-quality", "5",
           "--match-filter", "duration < 480", "--max-filesize", "25M", "--max-downloads", "1",
           "-o", outtmpl, f"ytsearch5:{query}"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def download(query, timeout=150):
    """Scarica solo l'audio dalla ricerca YouTube (yt-dlp) nella libreria. Ritorna il nome file o ''. """
    query = (query or "").strip()
    if not query:
        return ""
    with _lock:
        before = set(tracks())
        if len(before) >= MAX_TRACKS:
            raise RuntimeError(f"libreria piena ({MAX_TRACKS} canzoni): cancellane qualcuna")
        out = os.path.join(LIB, "%(title).90s.%(ext)s")
        r = _ytdlp_search(query, out, timeout)
        new = [t for t in tracks() if t not in before]
        if not new:
            last = next((l.strip() for l in reversed(r.stderr.splitlines()) if l.strip()), "yt-dlp fallito")
            raise RuntimeError(last[-160:])
        return new[0]


def resolve(track="", query=""):
    """File della canzone da usare per un video: libreria se c'e', altrimenti la scarica dalla query."""
    name = os.path.basename(track or "")
    if path(name):
        return path(name)
    q = (query or "").strip() or (track or "").strip()
    if not q:
        return ""
    hit = find(q)
    if hit:
        return path(hit)
    return path(download(q))


def preview(title):
    """File audio della canzone vera per l'anteprima di una scheda musicale: dalla libreria o scaricato da YouTube
    (cache in data/previews). Ritorna '' se non riesce (il server ripiega sul ritmo sintetizzato)."""
    hit = find(title)
    if hit:
        return path(hit)
    key = re.sub(r"[^a-z0-9]+", "_", _norm(title)).strip("_")[:80]
    if not key:
        return ""
    pat = os.path.join(PREV, key + ".*")
    cached = sorted(p for p in glob.glob(pat) if os.path.getsize(p) > 50000)
    if cached:
        return cached[0]
    with _prev_lock:
        cached = sorted(p for p in glob.glob(pat) if os.path.getsize(p) > 50000)
        if cached:
            return cached[0]
        try:
            _ytdlp_search(title, os.path.join(PREV, key + ".%(ext)s"), timeout=75)
        except Exception:
            pass
        cached = sorted(p for p in glob.glob(pat) if os.path.getsize(p) > 50000)
        if cached:
            for old in sorted(glob.glob(os.path.join(PREV, "*")), key=os.path.getmtime, reverse=True)[30:]:
                try: os.remove(old)
                except OSError: pass
            return cached[0]
    return ""
