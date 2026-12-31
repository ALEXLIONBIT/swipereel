#!/usr/bin/env python3
"""SwipeTube: un film orizzontale di circa 10 minuti, tutto generato sul PC.

  python3 tube.py story  <id> [--theme "..."]   storia e scene con Muse (Magnitude) -> data/tube/<id>/story.json
  python3 tube.py make   <id> [--only N,M]      fotogrammi, clip, voce, 1080p, montaggio, copertina (riprende da dove era)
  python3 tube.py night                         il film della notte, se attivo nelle Impostazioni

Ogni scena: fotogramma di partenza con Z-Image (o l'ultimo della scena prima, se "cont") -> clip con MiniMax H3 (audio
nativo) -> voce narrante -> upscaling a 1080p. I file in work/ già pronti non si rifanno: cancellane uno per rigenerarlo.
Nessuna foto o volto di persone vere: il protagonista umano ha sempre il casco chiuso.
"""
import argparse, contextlib, json, os, random, re, shutil, sqlite3, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
TUBE = os.path.join(DATA, "tube")
HOME = os.path.expanduser("~")
TOOLS = os.path.join(HOME, "ltx-tools")
PY = os.path.join(HOME, "comfyui-venv/bin/python")
TTS_PY = os.path.join(HOME, ".local/share/castvoice/clone-env-qwen/bin/python")
VOICES = os.path.join(HOME, ".local/share/castvoice/voices")
FONT = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"
COMFY = "http://127.0.0.1:8188"
MUSE = "hf:magnitudedev/Muse-Glimmer-1.5-30B-GGUF/IQ2_XXS/Muse-Glimmer-1.5-30B-IQ2_XXS.gguf"
W, H, FPS = 1024, 576, 24

DEFAULT_CAST = {
    "hero": "the robot knight, a tall humanoid robot in sleek deep blue metal armor with gold trim and a completely closed smooth metal "
            "helmet with one horizontal glowing cyan visor (a machine, not a person, no face), a glowing golden star on the chest plate",
    "dog": "a small friendly dog with a short white coat and one black ear",
}
ONLY = "These are the only characters: each appears exactly once, and there are no human beings anywhere."
LOOK = "Photorealistic cinematic film still, epic movie lighting, rich colors, sharp focus, no text, no letters, no watermark."


# I personaggi veri stanno solo sul PC (data/tube/cast.json): {"chiave": "descrizione in inglese"}. "hero" ha sempre il casco.
try:
    with open(os.path.join(TUBE, "cast.json"), encoding="utf8") as f:
        CAST = json.load(f)
except (OSError, ValueError):
    CAST = DEFAULT_CAST


def default_voice():
    """La voce clonata scelta in CastVoice."""
    try:
        with open(os.path.join(os.path.dirname(VOICES), "settings.json"), encoding="utf8") as f:
            v = str(json.load(f).get("voice", ""))
        if v.startswith("clone:"):
            return v[6:]
    except (OSError, ValueError):
        pass
    found = sorted(os.listdir(VOICES)) if os.path.isdir(VOICES) else []
    if not found:
        raise RuntimeError("Nessuna voce in CastVoice: registrane una")
    return found[0]


# --- utilità --------------------------------------------------------------------------------------------
def folder(fid):
    if not re.fullmatch(r"[\w-]{1,60}", fid):
        sys.exit("id non valido")
    d = os.path.join(TUBE, fid)
    os.makedirs(os.path.join(d, "work"), exist_ok=True)
    return d


def read(path, default=None):
    try:
        with open(path, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, obj):
    with open(path + ".tmp", "w", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def meta(d, **k):
    """Stato del film per la sezione SwipeTube."""
    p = os.path.join(d, "meta.json")
    m = read(p) or {"id": os.path.basename(d), "title": "Film in preparazione", "description": "", "created": time.time(),
                    "state": "generating", "progress": 0, "detail": "", "seconds": 0, "scenes": []}
    m.update(k)
    write(p, m)
    print(time.strftime("%H:%M:%S"), m["progress"], m["detail"], flush=True)


def sh(cmd, timeout=3600):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{os.path.basename(cmd[0])}: {(r.stderr or r.stdout)[-700:]}")
    return r.stdout


def seconds(path):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).strip() or 0)


def output_of(text):
    out = next((l.split(" ", 1)[1].strip() for l in reversed(text.splitlines()) if l.startswith("OUTPUT ")), "")
    if not os.path.isfile(out):
        raise RuntimeError("nessun file prodotto: " + text[-400:])
    return out


def post(url, body, timeout=20):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def comfy_up():
    try:
        urllib.request.urlopen(COMFY + "/system_stats", timeout=3)
        return True
    except OSError:
        return False


def comfy():
    if not comfy_up():
        subprocess.run(["systemctl", "--user", "start", "comfyui.service"], capture_output=True)
        for _ in range(180):
            if comfy_up():
                return
            time.sleep(1)
        raise RuntimeError("ComfyUI non parte")


def free_vram(unload=True):
    with contextlib.suppress(OSError):
        post(COMFY + "/free", {"unload_models": unload, "free_memory": True})
    for m in subprocess.run(["ollama", "ps"], capture_output=True, text=True).stdout.splitlines()[1:]:
        if m.split():
            subprocess.run(["ollama", "stop", m.split()[0]], capture_output=True)


def retry(job, what, tries=4, wait=90):
    """Di solito un errore è la scheda video occupata da qualcun altro: aspetto e riprovo."""
    for i in range(tries):
        try:
            return job()
        except Exception as e:
            print(f"{what}: tentativo {i + 1} fallito: {str(e)[:300]}", flush=True)
            if i == tries - 1:
                raise
            free_vram()
            time.sleep(wait)


# --- storia con Muse --------------------------------------------------------------------------------------
def muse(system, user, max_tokens=5000, temperature=0.9):
    body = {"model": MUSE, "reasoning_effort": "none", "temperature": temperature, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    last = None
    for _ in range(3):
        try:
            out = json.loads(post("http://127.0.0.1:10100/inference/v1/chat/completions", body, 1500))
            text = out["choices"][0]["message"]["content"]
            return json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        except Exception as e:
            last = e
            time.sleep(10)
    raise RuntimeError(f"Muse non ha risposto bene: {last}")


def muse_stop():
    subprocess.run([os.path.join(HOME, ".magnitude/bin/magnitude"), "models", "stop", MUSE], capture_output=True, timeout=120)


WRITER = """You are the screenwriter of an absurd, funny, family friendly 10 minute film made with an AI video generator.
Characters (use exactly these keys in "who"): {cast}.
The "hero" is the viewer and the face is never seen.
Rules: comedy battle only (foam, food, confetti, silly inventions); nobody is ever hurt; no real people, brands or written text on screen.
Every scene is ONE continuous shot of about {sec} seconds: one clear action, one place, at most these characters.
Reply with ONLY a JSON object."""


def make_story(d, theme, chapters=10, per=5, sec=12):
    system = WRITER.format(sec=sec, cast="; ".join(f'"{k}" = {v}' for k, v in CAST.items()))
    plan = muse(system, f"Theme: {theme}\nReturn {{\"title\": short Italian title, \"description\": Italian, 2-3 sentences, "
                        f"\"chapters\": [{chapters} items {{\"title\": Italian, \"summary\": English, 2 sentences, \"place\": English}}]}}. "
                        "Escalate the absurdity chapter after chapter; end with a warm, funny reconciliation.")
    write(os.path.join(d, "outline.json"), plan)
    scenes, previous = [], "(the film starts here)"
    for c, ch in enumerate(plan["chapters"][:chapters], 1):
        meta(d, detail=f"Muse scrive il capitolo {c} di {chapters}", progress=int(3 * c / chapters))
        got = muse(system, f"Film: {plan['title']}. Outline: {json.dumps([x['summary'] for x in plan['chapters']])}\n"
                           f"Write chapter {c}: {ch['title']} - {ch['summary']} (place: {ch['place']}).\n"
                           f"Previous scene: {previous}\nReturn {{\"scenes\": [{per} items {{\"title\": Italian, 2-5 words, "
                           "\"who\": [keys], \"still\": English 30-45 words describing the first frame (place, positions, poses, props, light; "
                           "do not describe the characters' looks), \"motion\": English 30-50 words, what happens and how the camera moves, "
                           "\"sound\": English, sound effects and music, \"narration\": Italian narrator line, MAX "
                           f"{int(sec * 1.9)} words, lively and funny}}]}}")
        for s in got["scenes"][:per]:
            s.update(chapter=ch["title"], cont=False)
            scenes.append(s)
        previous = scenes[-1]["motion"]
    for n, s in enumerate(scenes, 1):
        s["n"] = n
    story = {"title": plan["title"], "description": plan["description"], "seconds": sec, "scenes": scenes}
    write(os.path.join(d, "story.json"), story)
    muse_stop()
    return story


# --- immagini, clip, voce, 1080p ----------------------------------------------------------------------------
def cast(who):
    return "; ".join(CAST[w] for w in who if w in CAST)


def keyframe(d, s, path):
    who = s.get("who") or []
    prompt = f"{s['still']} " + (f"Characters: {cast(who)}. {ONLY} " if who else "") + (s.get("look") or LOOK)
    out = sh([PY, "-I", os.path.join(TOOLS, "image_gen.py"), "--prompt", prompt, "--width", "1280", "--height", "720",
              "--seed", str(s.get("seed", 2027 + s["n"])), "--prefix", f"swipetube/{os.path.basename(d)}"], 900)
    shutil.copyfile(output_of(out), path)


def clip(d, s, start, path, sec):
    who = s.get("who") or []
    prompt = ("Use the provided start image as the first frame. " + (f"Keep these characters EXACTLY the same: {cast(who)}. {ONLY} " if who else "")
              + (f"{s['look']} " if s.get("look") else "") + f"{s['motion']} Sound: {s['sound']}. No speech, no voices talking, no subtitles, no text.")
    out = sh([PY, "-I", os.path.join(TOOLS, "h3_gen.py"), "--image", start, "--width", str(W), "--height", str(H), "--seconds", str(sec),
              "--seed", str(s.get("seed", 100 + s["n"])), "--prefix", f"swipetube/{os.path.basename(d)}", "--prompt", prompt], 3600)
    shutil.move(output_of(out), path)


def voices(d, story, scenes):
    """Tutte le frasi del narratore in un colpo solo: il modello si carica una volta."""
    jobs = [{"text": s["narration"].strip()[:600], "out": files(d, s, "voice"), "seed": s.get("voice_seed", 2027 + s["n"])}
            for s in scenes if s.get("narration") and not os.path.isfile(files(d, s, "voice"))]
    if not jobs:
        return
    lst = os.path.join(d, "work", "voci.json")
    write(lst, jobs)
    sh([TTS_PY, "-I", os.path.join(ROOT, "server", "tube_voice.py"), os.path.join(VOICES, story.get("voice") or default_voice()), lst], 3600)


def compose(src, narration, hd, dst, caption=""):
    """Voce sopra l'audio della clip (che si abbassa), eventuale titolo del capitolo, dissolvenze brevi ai bordi."""
    dur = seconds(hd)
    vf = [f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p"]
    if caption:
        tf = dst + ".txt"
        with open(tf, "w", encoding="utf8") as f:
            f.write(caption)
        vf.append(f"drawtext=fontfile={FONT}:textfile={tf}:fontsize=58:fontcolor=white:borderw=4:bordercolor=black@0.85:"
                  "x=(w-text_w)/2:y=h-170:enable='between(t,0.4,4)'")
    ins = ["-i", hd, "-i", src]
    bg = "[1:a]aresample=48000,loudnorm=I=-20:TP=-2,aresample=48000"
    if narration and os.path.isfile(narration):
        ins += ["-i", narration]
        speed = max(1.0, min(1.35, seconds(narration) / max(1.0, dur - 0.9)))
        af = (f"{bg},volume=0.38[bg];[2:a]atempo={speed:.3f},aresample=48000,loudnorm=I=-15:TP=-1.5,aresample=48000,"
              "adelay=400|400,apad[vo];[bg][vo]amix=inputs=2:duration=first:normalize=0[mix];[mix]")
    else:
        af = f"{bg},"
    af += f"aformat=channel_layouts=stereo,afade=t=in:d=0.12,afade=t=out:st={max(0, dur - 0.18):.3f}:d=0.18[a]"
    sh(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", f"[0:v]{','.join(vf)}[v];{af}", "-map", "[v]", "-map", "[a]",
        "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", dst], 900)


def cover(d, story):
    base = os.path.join(d, "work", "cover_base.png")
    if not os.path.isfile(base):
        comfy()
        keyframe(d, {"n": 999, "seed": 4242, "who": list(CAST),
                     "still": story.get("cover") or "Epic movie poster composition: the hero in the middle facing the camera, the other characters huge and "
                              "heroic on the two sides, a gigantic golden clock almost at midnight behind them, fireworks, empty sky on top."}, base)
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(base).convert("RGB").resize((1920, 1080))
    draw, title = ImageDraw.Draw(im, "RGBA"), story["title"].upper()
    size = 130
    while True:
        font = ImageFont.truetype(FONT, size)
        lines = [""]
        for w in title.split():
            test = (lines[-1] + " " + w).strip()
            if draw.textlength(test, font=font) <= 1760 or not lines[-1]:
                lines[-1] = test
            else:
                lines.append(w)
        if len(lines) <= 2 or size <= 40:
            break
        size -= 8
    top = 1080 - 60 - len(lines) * (size + 14)
    draw.rectangle((0, top - 40, 1920, 1080), fill=(0, 0, 0, 120))
    for i, line in enumerate(lines):
        draw.text((960, top + i * (size + 14)), line, font=font, anchor="ma", fill=(255, 214, 66), stroke_width=7, stroke_fill=(10, 10, 20))
    im.save(os.path.join(d, "cover.jpg"), quality=92)


# --- il film -------------------------------------------------------------------------------------------
def files(d, s, kind):
    ext = {"key": "png", "voice": "wav"}.get(kind, "mp4")
    return os.path.join(d, "work", f"{kind}_{s['n']:03d}.{ext}")


def stage(d, name, only):
    """Un tipo di lavoro pesante alla volta, dentro la coda della scheda video (gpuq)."""
    if os.environ.get("GPUQ_HELD") != "1":
        r = subprocess.run(["python3", os.path.join(TOOLS, "gpuq.py"), "run", "--name", f"SwipeTube {name}", "--",
                            sys.executable, os.path.abspath(__file__), "stage", os.path.basename(d), "--name", name,
                            *(["--only", only] if only else [])])
        if r.returncode != 0:
            raise RuntimeError(f"fase «{name}» fallita")
        return
    if name == "storia":                      # Muse ha bisogno della scheda video: anche lui passa dalla coda
        if not read(os.path.join(d, "story.json")):
            free_vram()
            with open(os.path.join(d, "theme.txt"), encoding="utf8") as f:
                theme = f.read()
            retry(lambda: make_story(d, theme), "storia", 6, 120)
        return
    story = read(os.path.join(d, "story.json"))
    sec, total = story["seconds"], len(story["scenes"])
    scenes = [s for s in story["scenes"] if not only or str(s["n"]) in only.split(",")]
    if name == "voce":
        free_vram()
        meta(d, detail="Registro la voce narrante", progress=8)
        retry(lambda: voices(d, story, scenes), "voce")
    elif name == "immagini":
        comfy()
        free_vram(unload=False)
        for i, s in enumerate(scenes, 1):
            if not s.get("cont") and not os.path.isfile(files(d, s, "key")):
                meta(d, detail=f"Disegno la scena {s['n']} di {total}", progress=3 + int(5 * i / len(scenes)))
                retry(lambda: keyframe(d, s, files(d, s, "key")), f"immagine {s['n']}")
    elif name == "clip":
        comfy()
        free_vram()
        for s in scenes:
            if os.path.isfile(files(d, s, "clip")):
                continue
            meta(d, detail=f"Giro la scena {s['n']} di {total}: {s['title']}", progress=8 + int(67 * (s["n"] - 1) / total))
            start = files(d, s, "key")
            if s.get("cont") and s["n"] > 1:
                start = os.path.join(d, "work", f"last_{s['n']:03d}.png")
                sh(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.08", "-i", files(d, {"n": s["n"] - 1}, "clip"),
                    "-frames:v", "1", "-update", "1", start])
            retry(lambda: clip(d, s, start, files(d, s, "clip"), sec), f"clip {s['n']}")
    elif name == "1080p":
        free_vram()
        for s in scenes:
            if os.path.isfile(files(d, s, "hd")) or not os.path.isfile(files(d, s, "clip")):
                continue
            meta(d, detail=f"Porto in 1080p la scena {s['n']} di {total}", progress=75 + int(20 * (s["n"] - 1) / total))
            tmp = files(d, s, "hd") + ".part.mp4"
            with contextlib.suppress(FileNotFoundError):
                os.remove(tmp)
            retry(lambda: sh([PY, "-I", os.path.join(TOOLS, "upscale_video.py"), files(d, s, "clip"), tmp, "--height", "1080"]),
                  f"1080p {s['n']}")
            os.replace(tmp, files(d, s, "hd"))


def make(d, only=""):
    story = read(os.path.join(d, "story.json"))
    if not story:
        sys.exit("manca story.json")
    meta(d, title=story["title"], description=story["description"], state="generating",
         scenes=[{"n": s["n"], "title": s["title"], "text": s["narration"]} for s in story["scenes"]])
    try:
        stage(d, "voce", only)
        stage(d, "immagini", only)
        stage(d, "clip", only)
        stage(d, "1080p", only)
        if only:
            return
        parts, chapter = [], None
        for s in story["scenes"]:
            meta(d, detail=f"Monto la scena {s['n']}", progress=95 + int(3 * s["n"] / len(story["scenes"])))
            part = files(d, s, "part")
            caption = story["title"] if s["n"] == 1 else s["chapter"] if s["chapter"] != chapter else ""
            chapter = s["chapter"]
            if not os.path.isfile(part):
                compose(files(d, s, "clip"), files(d, s, "voice"), files(d, s, "hd"), part, caption)
            parts.append(part)
        lst = os.path.join(d, "work", "lista.txt")
        with open(lst, "w") as f:
            f.writelines(f"file '{x}'\n" for x in parts)
        film = os.path.join(d, "film.mp4")
        sh(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", film], 1800)
        cover(d, story)
        meta(d, state="ready", progress=100, detail="Pronto", seconds=round(seconds(film), 1))
    except BaseException as e:
        meta(d, state="error", detail=str(e)[:300] or "interrotto")
        raise
    finally:
        with contextlib.suppress(OSError):
            post(COMFY + "/free", {"unload_models": True, "free_memory": True})


def film(d, theme=""):
    """Tutto il film senza nessuno davanti: storia (se manca) e poi le riprese."""
    if theme:
        with open(os.path.join(d, "theme.txt"), "w", encoding="utf8") as f:
            f.write(theme)
    if not read(os.path.join(d, "story.json")):
        meta(d, state="generating", detail="Muse inventa la storia")
        stage(d, "storia", "")
    make(d)


def night():
    """Chiamato ogni ora dal timer: parte solo all'ora scelta, se attivo, e una volta al giorno."""
    db = sqlite3.connect(f"file:{os.path.join(DATA, 'social.db')}?mode=ro", uri=True)
    prefs = {k: json.loads(v) for k, v in db.execute("SELECT k,v FROM prefs")}
    db.close()
    hh, mm = str(prefs.get("tube_hour", "01:00")).split(":")[:2]
    now = time.localtime()
    late = (now.tm_hour * 60 + now.tm_min - int(hh) * 60 - int(mm)) % 1440        # il timer passa ogni 5 minuti
    if not prefs.get("tube_night", True) or late >= 60:
        return
    if subprocess.run(["systemctl", "--user", "is-active", "-q", "swipetube-film"]).returncode == 0:
        return                                  # c'è già un film in lavorazione
    d = folder(time.strftime("notte-%Y-%m-%d"))
    if (read(os.path.join(d, "meta.json")) or {}).get("state") == "ready":
        return
    was = json.loads(urllib.request.urlopen("http://127.0.0.1:8787/api/status", timeout=20).read()).get("enabled")
    if was:
        post("http://127.0.0.1:8787/api/enabled", {"enabled": False})
    try:
        themes = ["a silly treasure hunt across impossible worlds", "the great kitchen war over the last biscuit",
                  "a race to the moon on a flying sofa", "the dogs open a restaurant and everything goes wrong",
                  "a time machine made from a washing machine", "a kart race through dreams"]
        film(d, random.choice(themes))
    finally:
        if was:
            post("http://127.0.0.1:8787/api/enabled", {"enabled": True})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["story", "make", "film", "night", "stage"])
    ap.add_argument("id", nargs="?")
    ap.add_argument("--theme", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--name", default="")
    a = ap.parse_args()
    if a.cmd == "night":
        night()
    elif a.cmd == "story":
        make_story(folder(a.id), a.theme)
    elif a.cmd == "film":
        film(folder(a.id), a.theme)
    elif a.cmd == "make":
        make(folder(a.id), a.only)
    else:
        stage(folder(a.id), a.name, a.only)
