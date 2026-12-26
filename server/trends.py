"""Tendenze per l'agente (balletti, suoni virali, canzoni phonk/funk/natalizie), solo da fonti lecite:
  1. trend scritti a mano dall'utente (pannello PC);
  2. link TikTok incollati dall'utente nelle proposte: yt-dlp legge SOLO i metadati pubblici (titolo, hashtag, nome del suono);
  3. ricerca web opzionale tramite una TUA istanza SearXNG (cfg['search_url']);
  4. sempre: classifiche pubbliche Spotify (kworb.net) e tracklist dei mix viral su YouTube (metadati yt-dlp),
     cosi' l'agente conosce i titoli veri delle canzoni di moda (phonk, funk, slowed, natale...).
Nessuno scraping delle API interne di TikTok."""
import os
import datetime, html, json, re, subprocess, time, urllib.parse, urllib.request

REFRESH_EVERY = 6 * 3600
QUERIES = ["viral tiktok dance trend this week", "tiktok trending songs sounds this week",
           "tiktok viral challenge trend vertical video", "balli virali tiktok del momento"]
SONG_QUERIES = ["viral tiktok phonk funk songs playlist tracklist", "tiktok viral songs this week tracklist playlist",
                "brazilian phonk funk viral tiktok tracklist"]
SEASON_QUERIES = {11: ["christmas songs viral tiktok playlist tracklist"],
                  12: ["christmas songs viral tiktok playlist tracklist", "jingle bell rock tiktok trend"]}
KWORD = re.compile(r"^\s*(?:(?:\d{1,2}:)?\d{1,2}:\d{2}|[-•*]\s|\d{1,2}[.)]\s)\s*(.{3,100}?)\s*$")


def tiktok_reference(url):
    """Metadati pubblici di un video TikTok (non scarica il video). Ritorna una riga di testo o ''."""
    try:
        out = subprocess.run(["yt-dlp", "--dump-json", "--skip-download", "--no-warnings", "--no-playlist", url],
                             capture_output=True, text=True, timeout=60)
        d = json.loads(out.stdout.splitlines()[0])
    except Exception:
        return ""
    desc = (d.get("description") or d.get("title") or "").strip().replace("\n", " ")[:300]
    tags = " ".join(re.findall(r"#\w+", desc))[:120]
    sound = " - ".join(x for x in (d.get("track"), d.get("artist")) if x)
    parts = [f"TikTok reference video: {desc}"]
    if sound:
        parts.append(f"sound: {sound}")
    if d.get("duration"):
        parts.append(f"length: {int(d['duration'])}s")
    if tags:
        parts.append(f"hashtags: {tags}")
    return "; ".join(parts)


def _searx(base, q):
    url = f"{base.rstrip('/')}/search?" + urllib.parse.urlencode({"q": q, "format": "json", "time_range": "week"})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ai-tiktok-studio"}), timeout=30) as r:
        res = json.loads(r.read()).get("results", [])
    return [f"{x.get('title', '')}: {x.get('content', '')}"[:300] for x in res[:6]]


def _kworb(country, label, n=15):
    """Classifica Spotify del giorno (pagina pubblica kworb.net). Ritorna righe 'Spotify Global #1: Artista - Titolo'."""
    url = f"https://kworb.net/spotify/country/{country}.html"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
        page = r.read().decode("utf-8", "ignore")
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S)[1:n + 1]:
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        if len(cells) >= 3 and cells[0].isdigit() and cells[2]:
            out.append(f"Spotify {label} #{cells[0]}: {cells[2]}")
    return out


def _yt_songs(q, n=3):
    """Tracklist pubblica (titoli) dai primi video YouTube per una ricerca musicale di tendenza."""
    cmd = ["yt-dlp", "--skip-download", "--no-warnings", "--no-playlist", "--print", "%(title)s :: %(description)s",
           f"ytsearch{n}:{q}"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    songs, seen = [], set()
    for line in r.stdout.splitlines():
        if " :: " in line:                                # prima riga di ogni video: titolo :: inizio descrizione
            line = line.split(" :: ", 1)[1]
        m = KWORD.match(line)
        if not m:
            continue
        t = re.sub(r"\s*\(\d{1,2}:\d{2}\)\s*$", "", m.group(1)).strip(" –-•*|")
        if 3 < len(t) < 90 and "/" not in t and "http" not in t and t.lower() not in seen:
            seen.add(t.lower())
            songs.append(t)
    return songs[:10]


def collect_songs():
    """Titoli veri di canzoni di tendenza: classifica Spotify + tracklist dei mix phonk/funk/natalizi su YouTube."""
    rows = []
    for country, label in (("global_daily", "Global"), ("it_daily", "Italia")):
        try:
            rows += _kworb(country, label)
        except Exception:
            pass
    qs = list(SONG_QUERIES) + SEASON_QUERIES.get(datetime.date.today().month, [])
    for q in qs:
        try:
            rows += _yt_songs(q)
        except Exception:
            pass
    seen, out = set(), []
    for t in rows:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out


def refresh(store, force=False):
    """Ogni 6 ore aggiorna i trend: fonti web (SearXNG se configurato + classifiche/tracklist musicali sempre)."""
    base = store.cfg.get("search_url", "").strip()
    if not force and time.time() - float(store.kv_get("trends_at", "0")) < REFRESH_EVERY:
        return
    import agent                                   # import tardivo: agent importa questo modulo
    snippets = []
    if base:
        for q in QUERIES:
            try:
                snippets += _searx(base, q)
            except Exception as e:
                store.log(f"Ricerca trend fallita ({q}): {e}")
    songs = collect_songs()
    if not base and not songs:
        store.kv_set("trends_at", str(time.time()))
        return
    store.kv_set("trends_songs", "\n".join("- " + s for s in songs[:40]))
    today = datetime.date.today().strftime("%d/%m/%Y")
    msg = (f"Today is {today}. Web snippets about what is trending on TikTok right now:\n"
           + ("\n".join("- " + s for s in snippets[:24]) if snippets else "(no web search configured)") +
           "\n\nREAL SONG CHARTS AND VIRAL TRACKLISTS FROM THE WEB (use these exact titles, do not invent songs):\n" +
           "\n".join("- " + s for s in songs[:45]) +
           "\n\nExtract up to 10 CONCRETE vertical-video trends for right now. PRIORITIZE REAL SONGS: phonk, Brazilian funk, "
           "slowed/sped-up versions, Christmas songs in season, current hits. Write each song as one line: "
           "'SONG: Artist - Title (version) - genre - tempo in bpm if known - one short sentence IN ITALIAN on how it is used'. "
           "Then up to 4 dances/challenges/formats as: 'TREND: name - what people do (moves/visual) - music style and tempo'. "
           "Only use songs/trends actually supported by the sources; never invent titles or lyrics. Output only the lines.")
    try:
        text = agent._chat(store.cfg, [{"role": "user", "content": msg}], 0.3, 700)
        store.kv_set("trends_auto", text)
        store.log("Trend aggiornati (classifiche + tracklist + ricerca web)")
    except Exception as e:
        store.log(f"Riassunto trend con Qwen fallito: {e}")
    store.kv_set("trends_at", str(time.time()))


def current(store):
    """Testo dei trend da dare a Qwen (a mano + ricerca automatica)."""
    parts = []
    if store.cfg.get("trends_manual", "").strip():
        parts.append("Trends chosen by the user:\n" + store.cfg["trends_manual"].strip())
    if store.kv_get("trends_auto"):
        parts.append("Trends found by web search:\n" + store.kv_get("trends_auto"))
    if store.kv_get("trends_learned"):
        parts.append("Trends/music learned from videos the user sent (reuse the format/music when it fits):\n" +
                     store.kv_get("trends_learned"))
    return "\n\n".join(parts)


# --- video da commentare (link incollato da te) ---------------------------------------------
def source_link(text):
    """(link https di TikTok o YouTube trovato nel testo, piattaforma), oppure ("", "")."""
    for url in re.findall(r"https://\S+", text or ""):
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        for platform, domains in (("tiktok", ("tiktok.com",)), ("youtube", ("youtube.com", "youtu.be"))):
            if any(host == d or host.endswith("." + d) for d in domains):
                return url, platform
    return "", ""


def download_source(url, folder):
    """Scarica il video (max 10 minuti e 200 MB) -> (titolo, descrizione, file). RuntimeError se non si puo'."""
    out = os.path.join(folder, f"src_{int(time.time() * 1000)}.mp4")
    # "res:720" guarda il lato corto, cosi' vanno bene anche i video verticali; "--" = il link non e' mai un'opzione
    cmd = ["yt-dlp", "--no-warnings", "--no-playlist", "--max-filesize", "200M", "--match-filter", "duration <=? 600",
           "-f", "bv*+ba/b", "-S", "res:720,vcodec:h264", "--merge-output-format", "mp4",
           "-j", "--no-simulate", "-o", out, "--", url]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise RuntimeError("download troppo lento, riprova")
    if r.returncode != 0:
        raise RuntimeError("download fallito: " + (r.stderr.strip().splitlines() or ["errore di yt-dlp"])[-1][:200])
    if not os.path.exists(out):
        raise RuntimeError("video non scaricato: troppo lungo o troppo grande")
    try:
        info = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        info = {}
    return (info.get("title") or "Video")[:150], (info.get("description") or "")[:300], out
