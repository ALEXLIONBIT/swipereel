"""Tendenze per l'agente (balletti, suoni virali, formati verticali), solo da fonti lecite:
  1. trend scritti a mano dall'utente (pannello PC);
  2. link TikTok incollati dall'utente nelle proposte: yt-dlp legge SOLO i metadati pubblici (titolo, hashtag, nome del suono);
  3. ricerca web opzionale tramite una TUA istanza SearXNG (cfg['search_url']), riassunta da Qwen in elenco di trend.
Nessuno scraping delle API interne di TikTok."""
import json, re, subprocess, time, urllib.parse, urllib.request

REFRESH_EVERY = 6 * 3600
QUERIES = ["viral tiktok dance trend this week", "tiktok trending sounds songs this week",
           "tiktok viral challenge trend vertical video", "balli virali tiktok del momento"]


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


def refresh(store, force=False):
    """Se c'e' una ricerca configurata, ogni 6 ore chiede a Qwen di estrarre i trend dai risultati."""
    base = store.cfg.get("search_url", "").strip()
    if not base:
        return
    if not force and time.time() - float(store.kv_get("trends_at", "0")) < REFRESH_EVERY:
        return
    import agent                                   # import tardivo: agent importa questo modulo
    snippets = []
    for q in QUERIES:
        try:
            snippets += _searx(base, q)
        except Exception as e:
            store.log(f"Ricerca trend fallita ({q}): {e}")
    if not snippets:
        return
    msg = ("Web search snippets about what is trending on TikTok right now:\n" + "\n".join("- " + s for s in snippets[:24]) +
           "\n\nExtract up to 8 CONCRETE vertical-video trends (dances, challenges, formats, sound styles). "
           "One line each: 'name - what people do (moves/visual) - music style and tempo'. "
           "Do not name copyrighted lyrics. Only trends actually supported by the snippets. Output only the list.")
    text = agent._chat(store.cfg, [{"role": "user", "content": msg}], 0.3, 500)
    store.kv_set("trends_auto", text)
    store.kv_set("trends_at", str(time.time()))
    store.log("Trend aggiornati dalla ricerca web")


def current(store):
    """Testo dei trend da dare a Qwen (a mano + ricerca automatica)."""
    parts = []
    if store.cfg.get("trends_manual", "").strip():
        parts.append("Trends chosen by the user:\n" + store.cfg["trends_manual"].strip())
    if store.kv_get("trends_auto"):
        parts.append("Trends found by web search:\n" + store.kv_get("trends_auto"))
    return "\n\n".join(parts)
