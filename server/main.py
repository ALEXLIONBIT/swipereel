"""Server PC: API per telefono e pannello PC. Avvio: ./run.sh  ->  http://localhost:8787"""
import contextlib, hmac, io, json, os, re, shutil, subprocess, threading, time

import qrcode
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, ImageOps

import beat
import llm
import music
import sfx
import stt
import trends
from store import CHARACTERS, DATA, FACES, LIKED, ROOT, VIDEOS, Store
from worker import Worker, timer_next

store = Store()
worker = Worker(store)
REASON_DIR = os.path.join(DATA, "reasons")
os.makedirs(REASON_DIR, exist_ok=True)
SOURCE_DIR = os.path.join(DATA, "sources")      # video che alleghi per farli modificare
os.makedirs(SOURCE_DIR, exist_ok=True)

# motivi pronti da toccare sul telefono (dopo uno swipe); si possono combinare con testo e vocale
REASONS = {
    "up": ["Mi ha fatto ridere", "Idea geniale", "Finale a sorpresa", "Bella qualità", "Audio top",
           "Ritmo giusto", "Mi somiglia", "Assurdo al punto giusto"],
    "down": ["Non fa ridere", "Confuso / non si capisce", "Non mi somiglia", "Qualità brutta", "Noioso / lento",
             "Già visto", "Cringe", "Audio brutto", "Troppo strano", "Finale debole"],
}


DISCOVERY_PORT = 8788


def discovery_loop():
    """Risponde alle app sulla stessa rete: l'app trova i server disponibili e l'utente sceglie a quale collegarsi."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", DISCOVERY_PORT))
    except OSError as e:
        store.log(f"Ricerca server sulla rete non attiva: {e}")
        return
    while True:
        try:
            data, addr = s.recvfrom(512)
            if data.strip() != b"SWIPEREEL_DISCOVER":
                continue
            port = store.cfg["port"]
            ts = next((i["ip"] for i in lan_ips() if i["iface"].startswith("tailscale")), "")
            reply = {"app": "swipereel", "name": socket.gethostname() or "PC", "port": port,
                     "alt": f"{ts}:{port}" if ts else ""}
            s.sendto(json.dumps(reply).encode(), addr)
        except Exception:
            time.sleep(0.2)


@contextlib.asynccontextmanager
async def lifespan(app):
    worker.start()
    threading.Thread(target=discovery_loop, daemon=True).start()
    yield

THUMBS = os.path.join(DATA, "thumbs")
app = FastAPI(lifespan=lifespan)


# --- sicurezza: il PC stesso e' libero; dal telefono serve il codice di abbinamento --------------------
def check(request: Request):
    if request.client and request.client.host in ("127.0.0.1", "::1"):
        return
    tok = request.headers.get("x-token") or request.query_params.get("t") or ""
    if not hmac.compare_digest(tok, store.cfg["token"]):
        raise HTTPException(401, "codice non valido")


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path in ("/logo.svg", "/client"):     # pagina senza dati: il codice lo chiede lei per le API
        return await call_next(request)
    try:
        check(request)
    except HTTPException as e:
        return JSONResponse({"error": e.detail}, status_code=e.status_code)
    return await call_next(request)


def video_json(v):
    return {"id": v["id"], "title": v["title"], "description": v["description"],
            "tags": json.loads(v["tags"] or "[]"), "status": v["status"], "created": v["created"],
            "url": f"/api/video/{v['id']}", "hq": int(v.get("hq") or 0), "kind": v.get("kind") or "video",
            "reason_tags": json.loads(v.get("reason_tags") or "[]"), "reason_text": v.get("reason_text") or "",
            "source_url": v.get("source_url") or "", "comment": v.get("comment") or "",
            "comment_status": v.get("comment_status") or "", "platform": v.get("platform") or ""}


# --- pannello PC ----------------------------------------------------------------------------------------
@app.get("/")
def index():
    return FileResponse(os.path.join(ROOT, "server", "web", "index.html"))


@app.get("/logo.svg")
def logo():
    return FileResponse(os.path.join(ROOT, "assets", "logo.svg"), media_type="image/svg+xml")


@app.get("/client")
def client_page():
    """Lo swipe da PC (client Linux/Windows in client/)."""
    return FileResponse(os.path.join(ROOT, "server", "web", "client.html"))


# --- stato e comandi ------------------------------------------------------------------------------------
@app.get("/api/status")
def status():
    c = store.cfg
    ts = next((i["ip"] for i in lan_ips() if i["iface"].startswith("tailscale")), "")
    return {"ts": f"{ts}:{c['port']}" if ts else "", "enabled": c["enabled"], "timer": timer_next(c["timer"]), "state": worker.state, "pending": store.count("pending"),
            "liked": store.count("liked"), "disliked": store.count("disliked"), "max_queue": c["max_queue"],
            "faces": len(worker.faces()), "free_gb": round(shutil.disk_usage(DATA).free / 2**30, 1),
            "profile": store.kv_get("profile", ""), "log": store.recent_log(12)}


@app.post("/api/enabled")
async def set_enabled(request: Request):
    store.cfg["enabled"] = bool((await request.json()).get("enabled"))
    store.save_cfg()
    store.log("Agente " + ("ACCESO" if store.cfg["enabled"] else "SPENTO"))
    return {"enabled": store.cfg["enabled"]}


@app.get("/api/timer")
def get_timer():
    return {**store.cfg["timer"], "next": timer_next(store.cfg["timer"])}


@app.post("/api/timer")
async def set_timer(request: Request):
    body = await request.json()
    t = {"on": bool(body.get("on")), "start": str(body.get("start", "")), "stop": str(body.get("stop", ""))}
    if not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t[k]) for k in ("start", "stop")) or t["start"] == t["stop"]:
        raise HTTPException(400, "servono due orari diversi, es. 09:00 e 23:00")
    worker.set_timer(t)
    store.log(f"⏰ Timer {t['start']}-{t['stop']}" if t["on"] else "⏰ Timer disattivato")
    return get_timer()


EDITABLE = {"max_queue": int, "seconds": int, "width": int, "height": int, "notes": str, "model": str,
            "min_free_gb": int, "trends_manual": str, "search_url": str, "photo_share": float, "vision_model": str}


@app.get("/api/config")
def get_config():
    return {k: store.cfg[k] for k in EDITABLE}


@app.get("/api/models")
def get_models():
    """Modelli installati: Ollama e file .gguf per llama.cpp."""
    models = llm.list_models(store.cfg)
    ids = {m["id"] for m in models}
    # Ollama elenca i nomi con ':latest', in configurazione puo' esserci il nome corto
    current = {k: v + ":latest" if v not in ids and v + ":latest" in ids else v
               for k, v in ((k, store.cfg[k]) for k in ("model", "vision_model"))}
    return {**current, "models": models}


def check_models(body):
    """Accetto solo modelli che sono davvero sul PC: il nome finisce in un comando (llama-server)."""
    changed = {k: str(body[k]) for k in ("model", "vision_model") if k in body and str(body[k]) != store.cfg[k]}
    if not changed:
        return
    found = {m["id"]: m for m in llm.list_models(store.cfg)}
    for k, v in changed.items():
        if v not in found or (k == "vision_model" and not found[v]["vision"]):
            raise HTTPException(400, f"modello non disponibile: {v}")
        store.log(("Modello per le idee: " if k == "model" else "Modello che guarda foto e video: ") + found[v]["name"])


@app.post("/api/config")
async def set_config(request: Request):
    body = await request.json()
    check_models(body)
    for k, cast in EDITABLE.items():
        if k in body:
            v = cast(body[k])
            if cast is int and k in ("width", "height"):
                v = max(256, v // 64 * 64)
            if k == "seconds":
                v = min(max(v, 5), 20)
            store.cfg[k] = v
    store.save_cfg()
    return get_config()


@app.post("/api/credentials")
async def set_credential(request: Request):
    """Salva un token di pubblicazione (TikTok o YouTube). Lo metti tu, io lo leggo solo da qui o da env."""
    body = await request.json()
    for k, v in body.items():
        if k in ("tiktok_token", "youtube_token"):
            store.set_credential(k.upper(), str(v))
    return {"ok": True}


# --- foto del viso --------------------------------------------------------------------------------------
@app.get("/api/faces")
def faces():
    return [os.path.basename(p) for p in worker.faces()]


@app.post("/api/faces")
async def add_face(file: UploadFile = File(...)):
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(await file.read()))).convert("RGB")   # raddrizza le foto da telefono
    except Exception:
        raise HTTPException(400, "non è un'immagine")
    img.thumbnail((1536, 1536))
    name = f"face_{int(time.time() * 1000)}.jpg"
    img.save(os.path.join(FACES, name), quality=93)
    store.log("Foto aggiunta: " + name)
    return {"name": name}


@app.get("/api/faces/{name}")
def get_face(name: str):
    p = os.path.join(FACES, os.path.basename(name))
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


@app.delete("/api/faces/{name}")
def del_face(name: str):
    p = os.path.join(FACES, os.path.basename(name))
    if os.path.exists(p):
        os.remove(p)
    return {"ok": True}


# --- persone secondarie (opzionali): cane, amici, altri partecipanti ------------------------------------
@app.get("/api/characters")
def characters():
    return [{"id": c["id"], "name": c["name"], "description": c["description"], "has_photo": bool(c.get("photo"))}
            for c in store.characters()]


@app.post("/api/characters")
async def add_character(name: str = Form(""), description: str = Form(""), photo: UploadFile = File(None)):
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(400, "scrivi il nome (es. «il cane»)")
    fname = ""
    if photo is not None:
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(await photo.read()))).convert("RGB")
        except Exception:
            raise HTTPException(400, "la foto non è un'immagine valida")
        img.thumbnail((1024, 1024))
        fname = f"char_{int(time.time() * 1000)}.jpg"
        img.save(os.path.join(CHARACTERS, fname), quality=92)
    cid = store.add_character(name, description.strip(), fname)
    store.log(f"👥 Persona secondaria aggiunta: {name}")
    return {"id": cid, "name": name[:60], "description": description.strip()[:500], "has_photo": bool(fname)}


@app.get("/api/characters/{cid}/photo")
def character_photo(cid: int):
    c = store.get_character(cid)
    if not c or not c.get("photo"):
        raise HTTPException(404)
    p = os.path.join(CHARACTERS, os.path.basename(c["photo"]))
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


@app.delete("/api/characters/{cid}")
def delete_character(cid: int):
    c = store.delete_character(cid)
    if not c:
        raise HTTPException(404)
    if c.get("photo"):
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(CHARACTERS, os.path.basename(c["photo"])))
    store.log(f"👥 Persona secondaria eliminata: {c['name']}")
    return {"ok": True}


# --- feed, voti, motivi ---------------------------------------------------------------------------------
@app.get("/api/feed")
def feed(limit: int = 6):
    return [video_json(v) for v in store.feed(limit)]


@app.get("/api/trendcards")
def trendcards(limit: int = 3):
    return store.trendcards("pending", limit)


@app.get("/api/trendcards/{tid}/audio")
def trendcard_audio(tid: int):
    """Anteprima audio: per le schede musicali la canzone vera (libreria o YouTube, cache in data/previews);
    altrimenti (o se il download non riesce) il ritmo sintetizzato con genere e tempo della scheda."""
    c = store.get_trendcard(tid)
    if not c:
        raise HTTPException(404)
    if c.get("kind") == "music":
        real = music.preview(c["title"])
        if real:
            media = "audio/mpeg" if real.lower().endswith(".mp3") else "audio/mp4"
            return FileResponse(real, media_type=media, headers={"Cache-Control": "max-age=86400"})
    genre, bpm = beat.infer(c["title"], c["description"], c.get("genre"), c.get("bpm"), c["kind"])
    path = os.path.join(THUMBS, f"beat_{genre}_{bpm}.wav")
    os.makedirs(THUMBS, exist_ok=True)
    if not os.path.exists(path):
        beat.render(genre, bpm, path)
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "max-age=86400"})


@app.post("/api/trendcards/{tid}/vote")
async def vote_trendcard(tid: int, request: Request):
    body = await request.json()
    v = body.get("vote")
    if v == "skip":                      # scrollata via: non e' un voto, ma non la rivedi piu'
        store.vote_trendcard(tid, "skipped")
        store.log(f"⏭ trend #{tid} saltato")
        return {"ok": True, "pending": store.count_trendcards()}
    up = v == "up"
    store.vote_trendcard(tid, "liked" if up else "disliked")
    store.log(f"{'👍' if up else '👎'} trend #{tid}")
    return {"ok": True, "pending": store.count_trendcards()}


@app.post("/api/hd/{vid}")
def request_hd(vid: int):
    """Tasto Scarica dell'app: crea (con priorita') la versione HD di questo video o foto. L'app poi chiede /api/hd/{id}."""
    v = store.get(vid)
    if not v or v["status"] not in ("liked", "pending") or v.get("deleted"):
        raise HTTPException(404, "non disponibile")
    if int(v.get("hq") or 0) != 1:
        store.request_hd(vid)
    return hd_state(vid)


@app.get("/api/hd/{vid}")
def hd_state(vid: int):
    v = store.get(vid)
    if not v:
        raise HTTPException(404, "non trovato")
    st = worker.state if hasattr(worker, "state") else {}
    detail = str(st.get("detail", ""))
    return {"hq": int(v.get("hq") or 0), "enabled": bool(store.cfg["enabled"]), "phase": st.get("phase", ""),
            "working": st.get("phase") == "video" and detail.startswith("Alta qualità") and v["title"] in detail,
            "progress": int(st.get("progress", 0) or 0)}


@app.post("/api/liked/delete")
async def delete_liked(request: Request):
    """Elimina dai preferiti i video scelti (file + miniatura). Il 'mi piace' resta come segnale per l'agente."""
    body = await request.json()
    n = 0
    for vid in {int(x) for x in body.get("ids", [])}:
        v = store.get(vid)
        if not v or v["status"] != "liked":
            continue
        for path in (v.get("file"), os.path.join(THUMBS, f"{vid}.jpg")):
            if path:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(path)
        store.mark_deleted(vid)
        n += 1
    store.log(f"🗑 Eliminati {n} dai preferiti")
    return {"deleted": n}


@app.get("/api/liked")
def liked():
    return [video_json(v) for v in store.list("liked", 500, "DESC")]


@app.get("/api/history")
def history():
    out = []
    for st in ("liked", "disliked"):
        out += store.list(st, 40, "DESC")
    out.sort(key=lambda v: v["voted"] or 0, reverse=True)
    return [video_json(v) for v in out[:40]]


@app.get("/api/video/{vid}")
def video(vid: int, as_video: int = 0):
    v = store.get(vid)
    if not v or not v["file"] or not os.path.exists(v["file"]):
        raise HTTPException(404)
    if as_video and v["file"].lower().endswith(".png"):
        return FileResponse(photo_video(vid, v["file"]), media_type="video/mp4")
    return FileResponse(v["file"], media_type="image/png" if v["file"].lower().endswith(".png") else "video/mp4")


def photo_video(vid, photo):
    """La foto come video verticale di 5 secondi (YouTube Shorts non accetta immagini)."""
    os.makedirs(THUMBS, exist_ok=True)
    out = os.path.join(THUMBS, f"{vid}_video.mp4")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(photo):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", photo, "-f", "lavfi", "-i", "anullsrc",
                            "-t", "5", "-r", "30", "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,"
                            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p", "-c:v", "libx264", "-crf", "18",
                            "-c:a", "aac", "-shortest", out], capture_output=True, timeout=120)
        if r.returncode != 0:
            raise HTTPException(500, "video dalla foto non creato")
    return out


@app.get("/api/thumb/{vid}")
def thumb(vid: int):
    """Miniatura del video (un fotogramma a ~1 secondo), per la galleria dei preferiti."""
    v = store.get(vid)
    if not v or not v["file"] or not os.path.exists(v["file"]):
        raise HTTPException(404)
    os.makedirs(THUMBS, exist_ok=True)
    out = os.path.join(THUMBS, f"{vid}.jpg")
    if not os.path.exists(out):
        seek = [] if v["file"].lower().endswith(".png") else ["-ss", "1"]
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *seek, "-i", v["file"], "-frames:v", "1",
                            "-vf", "scale=360:-2", "-q:v", "4", out], capture_output=True, timeout=60)
        if r.returncode != 0 or not os.path.exists(out):
            raise HTTPException(500, "miniatura non creata")
    return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/reasons")
def reasons():
    return REASONS


@app.post("/api/vote")
async def vote(request: Request):
    body = await request.json()
    v = store.get(int(body["id"]))
    if not v:
        raise HTTPException(404)
    up = body["vote"] == "up"
    if v["status"] == "pending":
        if up:       # pollice in su: il video va nei preferiti e non si cancella piu'
            dest = os.path.join(LIKED, os.path.basename(v["file"]))
            shutil.move(v["file"], dest)
            store.set_status(v["id"], "liked", dest)
        else:        # pollice in giu': si cancella il file (resta il record per far imparare l'agente)
            with contextlib.suppress(FileNotFoundError):
                os.remove(v["file"])
            store.set_status(v["id"], "disliked")
        store.log(f"{'👍' if up else '👎'} #{v['id']} {v['title']}")
    if v.get("kind") == "source":
        if up:
            store.set_comment(v["id"], v.get("comment") or "", "approved")
            store.log(f"👍 commento approvato #{v['id']}")
        else:
            store.set_comment(v["id"], v.get("comment") or "", "dropped")
            store.log(f"👎 commento scartato #{v['id']}")
        return {"ok": True, "pending": store.count("pending")}
    return {"ok": True, "pending": store.count("pending")}


@app.post("/api/reason")
async def reason(id: int = Form(...), tags: str = Form("[]"), text: str = Form(""), audio: UploadFile = File(None)):
    """Motivo del voto: chip + testo + vocale (trascritto in background). Tutto facoltativo."""
    v = store.get(id)
    if not v:
        raise HTTPException(404)
    store.set_reason(id, tags=[t for t in json.loads(tags) if isinstance(t, str)][:10], text=text.strip()[:600])
    if audio is not None:
        path = os.path.join(REASON_DIR, f"{id}_{int(time.time())}.m4a")
        with open(path, "wb") as f:
            f.write(await audio.read())
        store.set_reason(id, audio=path)

        def work():
            try:
                heard = stt.transcribe(path)
                cur = (store.get(id).get("reason_text") or "").strip()
                store.set_reason(id, text=(cur + " " + heard).strip() if heard else cur)
                store.log(f"Vocale #{id}: {heard[:120]}")
            except Exception as e:
                store.log(f"Trascrizione fallita: {e}")
        threading.Thread(target=work, daemon=True).start()
    return {"ok": True}


@app.post("/api/publish/{vid}")
def publish_source_api(vid: int):
    """Pubblica il commento approvato su TikTok/YouTube usando il tuo token (da env o da /api/credentials)."""
    v = store.get(vid)
    if not v or v.get("kind") != "source" or v.get("comment_status") != "approved":
        raise HTTPException(404, "nessun commento approvato da pubblicare")
    platform = (v.get("platform") or "tiktok").lower()
    token = store.get_credential(f"{platform.upper()}_TOKEN", "")
    if not token:
        raise HTTPException(400, f"Token {platform} non configurato. Metti {platform.upper()}_TOKEN come variabile d'ambiente o usa POST /api/credentials.")
    try:
        import publish
        if platform == "tiktok":
            publish.publish_tiktok(token, v["file"], v.get("comment") or "")
        elif platform == "youtube":
            publish.publish_youtube(token, v["file"], v.get("comment") or "")
        else:
            raise ValueError(f"Piattaforma non supportata: {platform}")
        store.set_published(vid)
        store.log(f"📤 Commento pubblicato su {platform}: #{vid}")
        return {"ok": True, "published": True}
    except Exception as e:
        store.log(f"Pubblicazione fallita #{vid}: {e}")
        raise HTTPException(500, str(e)[:300])


@app.get("/api/thoughts")
def thoughts(after: int = 0, limit: int = 60):
    """Cosa pensa e cosa fa l'agente, dal più recente. 'now' è lo stato in tempo reale."""
    return {"now": worker.state, "enabled": store.cfg["enabled"], "items": store.thoughts(after, min(limit, 200))}


# --- segnalazioni: "cosa non va" dall'app ------------------------------------------------------------------
@app.post("/api/reports")
def add_report(text: str = Form(""), video_id: int = Form(0), info: str = Form(""), audio: UploadFile = File(None)):
    """Segnala un problema (testo e/o vocale). Se riguarda il video che stai guardando, quel video viene TOLTO
    dal feed e cancellato, e non conta per quello che impara l'agente."""
    text = text.strip()
    if audio is not None:
        path = os.path.join(REASON_DIR, f"report_{int(time.time())}.m4a")
        with open(path, "wb") as f:
            shutil.copyfileobj(audio.file, f)
        try:
            text = (text + " " + stt.transcribe(path)).strip()
        except Exception as e:
            store.log(f"Trascrizione del report fallita: {e}")
    title = ""
    if video_id:
        v = store.get(video_id)
        if v:
            title = v["title"]
            if v["status"] == "pending" and v["file"]:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(v["file"])
            if v["status"] == "pending":
                store.set_status(video_id, "reported")      # fuori dal feed e dall'apprendimento
    if not text and not video_id:
        raise HTTPException(400, "report vuoto")
    rid = store.add_report(text[:1500], video_id, title, info[:300])
    store.log(f"🚩 Report #{rid}: {text[:90]}")
    return {"id": rid, "text": text, "removed": bool(video_id)}


@app.get("/api/reports")
def get_reports(status: str = ""):
    return store.reports(status or None)


@app.post("/api/reports/{rid}/{status}")
def report_status(rid: int, status: str):
    if status not in ("open", "fixed"):
        raise HTTPException(400, "stato non valido")
    store.set_report_status(rid, status)
    return {"ok": True}


# --- proposte di video e trend ----------------------------------------------------------------------------
@app.get("/api/proposals")
def proposals():
    return store.proposals()


@app.post("/api/proposals")
def add_proposal(text: str = Form(""), audio: UploadFile = File(None), video: UploadFile = File(None),
                 image: UploadFile = File(None), source_id: int = Form(0), type: str = Form("video")):
    """Una tua idea per l'AI: testo e/o vocale (trascritto), anche con un link TikTok da cui leggere i metadati pubblici.
    type: "video" (default) o "photo" per chiedere una foto invece di un video.
    Se alleghi un video/immagine (o indichi un tuo video con source_id) l'AI lo MODIFICA invece di crearne uno nuovo."""
    text = text.strip()
    source = ""
    if video is not None:
        source = os.path.join(SOURCE_DIR, f"src_{time.time_ns()}.mp4")
        with open(source, "wb") as f:
            shutil.copyfileobj(video.file, f)
    elif image is not None:
        source = os.path.join(SOURCE_DIR, f"src_{time.time_ns()}.jpg")
        with open(source, "wb") as f:
            shutil.copyfileobj(image.file, f)
    elif source_id:
        v = store.get(source_id)
        if not v or not v["file"] or not os.path.exists(v["file"]):
            raise HTTPException(404, "video/immagine da modificare non trovato")
        source = v["file"]
    if audio is not None:
        path = os.path.join(REASON_DIR, f"proposta_{int(time.time())}.m4a")
        with open(path, "wb") as f:
            shutil.copyfileobj(audio.file, f)
        try:
            heard = stt.transcribe(path)
        except Exception as e:
            raise HTTPException(500, f"trascrizione fallita: {e}")
        text = (text + " " + heard).strip()
    if len(text) < 3 and not source:
        raise HTTPException(400, "proposta vuota")
    if not source and re.search(r"\b(edit|edita|editare|modific\w*|montaggio|rimonta\w*)\b", text, re.I):
        last = store.list("liked", 1, "DESC")           # "edita il video" senza allegato: l'ultimo che hai salvato
        if last and last[0]["file"] and os.path.exists(last[0]["file"]):
            source = last[0]["file"]
            store.log(f"Montaggio senza allegato: uso il tuo ultimo preferito #{last[0]['id']}")
    ref = ""
    m = re.search(r"https?://\S*tiktok\.com\S*", text)
    if m:
        ref = trends.tiktok_reference(m.group(0))
    pid = store.add_proposal(text[:800] or "Montaggio automatico", ref, source, type)
    store.log(f"Proposta #{pid}{(' (copia con te)' if type == 'copia' else ' (montaggio)') if source else ''} [{type}]: {text[:80]}")
    return {"id": pid, "text": text, "reference": ref, "edit": bool(source), "type": type}


@app.delete("/api/proposals/{pid}")
def del_proposal(pid: int):
    store.delete_proposal(pid)
    return {"ok": True}


@app.get("/api/source")
def sources():
    return store.sources()


@app.post("/api/source")
def add_source(body: dict):
    """Incolli un link TikTok/YouTube Shorts: lo scarico, l'AI scrive un commento, tu decidi con lo swipe."""
    url, platform = trends.source_link(str(body.get("url", "")))
    if not url:
        raise HTTPException(400, "incolla un link https di TikTok o di YouTube Shorts")
    try:
        title, desc, out = trends.download_source(url, VIDEOS)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    vid = store.add_source_video(title, desc, out, url, platform)
    store.think("source", f"Nuovo video da commentare ({platform})", title)
    return {"id": vid, "title": title, "platform": platform, "agent_on": bool(store.cfg["enabled"])}


@app.get("/api/trends")
def get_trends():
    return {"auto": store.kv_get("trends_auto", ""), "songs": store.kv_get("trends_songs", ""),
            "updated": float(store.kv_get("trends_at", "0")), "manual": store.cfg["trends_manual"],
            "search_url": store.cfg["search_url"]}


# --- canzoni VERE per i video (libreria data/music) ---------------------------------------------------------
@app.get("/api/music")
def music_list():
    return {"tracks": music.tracks(), "max": music.MAX_TRACKS}


@app.post("/api/music")
async def music_upload(files: list[UploadFile] = File(...)):
    added = []
    for f in files:
        suffix = os.path.splitext(f.filename or "")[1].lower()
        if suffix not in music.EXTS:
            raise HTTPException(400, "formato non supportato (usa mp3, m4a, wav, ogg, opus, aac, flac)")
        tmp = os.path.join(music.LIB, f".up_{int(time.time() * 1000)}{suffix}")
        with open(tmp, "wb") as out:
            shutil.copyfileobj(f.file, out)
        try:
            added.append(music.add_file(tmp, f.filename))
        except Exception as e:
            raise HTTPException(400, str(e))
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.remove(tmp)
    store.log("🎵 Canzoni aggiunte: " + ", ".join(added))
    return {"added": added, "tracks": music.tracks()}


@app.post("/api/music/search")
def music_search(body: dict):
    query = str((body or {}).get("query") or "").strip()
    if not query:
        raise HTTPException(400, "scrivi il nome di una canzone")
    try:
        name = music.find(query) or music.download(query)
    except Exception as e:
        raise HTTPException(400, str(e)[-300:])
    store.log(f"🎵 Canzone scaricata: {name}")
    return {"name": name, "tracks": music.tracks()}


@app.delete("/api/music/{name}")
def music_delete(name: str):
    if not music.delete(name):
        raise HTTPException(404)
    store.log("🎵 Canzone eliminata: " + os.path.basename(name))
    return {"ok": True, "tracks": music.tracks()}


# --- effetti sonori / meme sound (data/sfx) -----------------------------------------------------------
@app.get("/api/sfx")
def sfx_list():
    return {"tracks": sfx.tracks(), "max": sfx.MAX_TRACKS}


@app.post("/api/sfx")
async def sfx_upload(files: list[UploadFile] = File(...)):
    added = []
    for f in files:
        suffix = os.path.splitext(f.filename)[1].lower()
        if suffix not in sfx.EXTS:
            continue
        tmp = os.path.join(sfx.LIB, f".up_{int(time.time() * 1000)}{suffix}")
        with open(tmp, "wb") as out:
            shutil.copyfileobj(f.file, out)
        added.append(sfx.add_file(tmp, f.filename))
    return {"added": added, "tracks": sfx.tracks()}


@app.post("/api/sfx/search")
def sfx_search(body: dict):
    query = (body.get("query") or "").strip()
    if not query:
        raise HTTPException(400, "query vuota")
    try:
        name = sfx.find(query) or sfx.download(query)
    except Exception as e:
        raise HTTPException(400, str(e)[-300:])
    store.log(f"🔊 SFX scaricato: {name}")
    return {"name": name, "tracks": sfx.tracks()}


@app.delete("/api/sfx/{name}")
def sfx_delete(name: str):
    if not sfx.delete(name):
        raise HTTPException(404)
    store.log("🔊 SFX eliminato: " + os.path.basename(name))
    return {"ok": True, "tracks": sfx.tracks()}


@app.post("/api/trends/refresh")
def refresh_trends():
    if not store.cfg["search_url"]:
        raise HTTPException(400, "nessuna ricerca configurata (search_url)")
    threading.Thread(target=lambda: trends.refresh(store, force=True), daemon=True).start()
    return {"ok": True}


# --- abbinamento telefono -------------------------------------------------------------------------------
def lan_ips():
    out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True).stdout
    ips = []
    for m in re.finditer(r"\d+: (\S+)\s+inet (\d+\.\d+\.\d+\.\d+)", out):
        iface, ip = m.groups()
        if iface == "lo" or iface.startswith(("docker", "virbr", "br-", "veth")):
            continue
        ips.append({"iface": iface, "ip": ip})
    ips.sort(key=lambda x: (not x["ip"].startswith(("192.168.", "10.")), x["ip"]))   # prima la rete di casa
    return ips


@app.get("/api/pair")
def pair():
    port = store.cfg["port"]
    return {"ips": lan_ips(), "port": port, "token": store.cfg["token"]}


@app.get("/api/qr.png")
def qr():
    ips = lan_ips()
    ip = ips[0]["ip"] if ips else "127.0.0.1"
    ts = next((i["ip"] for i in ips if i["iface"].startswith("tailscale")), "")
    img = qrcode.make(f"aitiktok://{ip}:{store.cfg['port']}/{store.cfg['token']}" + (f"?alt={ts}:{store.cfg['port']}" if ts else ""))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png")
