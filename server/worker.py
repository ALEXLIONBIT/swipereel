"""Il ciclo che non si ferma mai: idea (Qwen) -> video (LTX) -> coda da giudicare. Si comanda con cfg['enabled']."""
import contextlib, glob, json, os, random, re, shutil, signal, subprocess, threading, time, urllib.request

import agent
import nsfw
import trends
from store import FACES, VIDEOS

LTX_TOOLS = os.path.expanduser(os.environ.get("LTX_TOOLS", "~/ltx-tools"))
LONG = os.path.join(LTX_TOOLS, "long_video.py")             # gestisce da solo coda GPU, VRAM, ComfyUI
PY = os.path.expanduser(os.environ.get("COMFY_PY", "~/comfyui-venv/bin/python"))
EDGE = os.path.join(LTX_TOOLS, "venv_tts/bin/edge-tts")     # voce narrante (facoltativa)
UPSCALE = os.path.join(LTX_TOOLS, "upscale_video.sh")
UPSCALE_IMG = os.path.join(LTX_TOOLS, "upscale_image.sh")
MAKE_IMAGE = os.path.join(LTX_TOOLS, "make_image.sh")        # Z-Image Turbo (sfondi)
COMPOSE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compose.py")
CUTS = os.path.join(os.path.dirname(FACES), "cutouts")
CLOSE = (" Framing: medium close-up on the person and the action, handheld; the face stays recognisable and the same throughout. "
         "The person is busy with the action and looks at what is happening, not posing or smiling at the camera; expression fits the moment.")
CLOSE_WIDE = (" Framing: medium shot from the thighs up, the whole upper body and arms stay visible and in focus for the whole clip; "
              "the same face throughout. The top is a long, loose, fully covering shirt or hoodie that reaches the hips: no bare belly or midriff, "
              "no crop top. Natural realistic motion only: no transparent goo, bubbles, melting or morphing of the body or head.")
WIDE_WORDS = ("medium shot", "wide shot", "full body", "thighs", "waist up", "mid-shot", "three-quarter")


ID_LOCK = (" IDENTITY LOCK: the person keeps EXACTLY the same face, skin tone, eyes, nose and curly dark brown hair as in the first frame of the "
           "whole video, in every moment of this clip; the face never changes, ages or becomes someone else."
           " The person is FULLY CLOTHED from neck to feet in the same outfit at every moment: no bare skin beyond face, hands and forearms, "
           "no clothes coming off, shrinking or vanishing, family-friendly content only.")


def closing(idea):
    """Inquadratura finale: stretta di default, larga quando la gag e' un ballo / serve il corpo."""
    txt = " ".join([idea.get("clip1", ""), idea.get("clip2", "")] + list(idea.get("extra", []))).lower()
    return CLOSE_WIDE if any(w in txt for w in WIDE_WORDS) else CLOSE
FONT = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"


class Worker(threading.Thread):
    def __init__(self, store):
        super().__init__(daemon=True, name="worker")
        self.store = store
        self.state = {"phase": "spento", "detail": "", "progress": 0, "since": time.time()}
        self.proc = None
        self.errors = 0

    # -- stato visibile a PC e telefono -------------------------------------------------
    def set(self, phase, detail="", progress=0):
        if phase != self.state["phase"]:
            self.state["since"] = time.time()
        self.state.update(phase=phase, detail=detail, progress=progress)

    def faces(self):
        return sorted(p for ext in ("jpg", "jpeg", "png") for p in glob.glob(os.path.join(FACES, "*." + ext)))

    def sleep(self, secs):
        end = time.time() + secs
        while time.time() < end and self.store.cfg["enabled"]:
            time.sleep(1)

    # -- ciclo ----------------------------------------------------------------------------
    def run(self):
        self.store.log("Worker avviato")
        while True:
            try:
                self.tick()
            except Exception as e:
                self.errors += 1
                wait = min(300, 20 * 2 ** self.errors)
                self.store.log(f"ERRORE: {e} (riprovo tra {wait}s)")
                self.store.think("errore", "Qualcosa è andato storto, riprovo", f"{e}\n\nRiprovo tra {wait} secondi.")
                self.set("errore", f"{e} - riprovo tra {wait}s")
                self.sleep(wait)

    def tick(self):
        s, cfg = self.store, self.store.cfg
        if not cfg["enabled"]:
            self.set("spento")
            return time.sleep(1.5)
        if not self.faces():
            self.set("serve_foto", "Carica almeno una foto del tuo viso dal PC")
            return time.sleep(3)
        if s.expire_trendcards():
            s.log("Domande trend senza risposta: scadute, vado avanti da solo")
        hq = s.next_hq()
        if hq:                                      # i video piaciuti passano da bozza ad alta qualita'
            return self.upscale_liked(hq)
        pending = s.count("pending")
        if pending >= cfg["max_queue"] and not s.next_proposal():     # una tua proposta salta la pausa
            self.set("coda_piena", f"{pending} video aspettano il tuo giudizio")
            return time.sleep(3)
        free = shutil.disk_usage(VIDEOS).free / 2**30
        if free < cfg["min_free_gb"]:
            self.set("disco_pieno", f"Solo {free:.1f} GB liberi (minimo {cfg['min_free_gb']})")
            return time.sleep(10)

        # 1) idea
        self.free_comfy()
        self.set("idea", "Qwen sta inventando una gag...")
        try:
            agent.update_profile(s)
        except Exception as e:
            s.log(f"Aggiornamento profilo fallito: {e}")
        try:
            trends.refresh(s)
        except Exception as e:
            s.log(f"Aggiornamento trend fallito: {e}")
        if s.count_trendcards() < 3:                # schede trend/balli/musica da farti votare nello swipe
            self.set("idea", "Elenco balli, musiche e trend...")
            try:
                agent.make_trend_cards(s)
            except Exception as e:
                s.log(f"Elenco trend fallito: {e}")
            self.set("idea", "Qwen sta inventando una gag...")
        prop = s.next_proposal()        # le proposte dell'utente passano davanti a tutto
        if prop and prop.get("source"):                      # proposta di MONTAGGIO di un video esistente
            if os.path.exists(prop["source"]):
                return self.edit_proposal(prop)
            s.finish_proposal(prop["id"], status="failed")
            raise RuntimeError("Il video da modificare non esiste piu'")
        if prop and not prop.get("source") and self.wants_photo(prop["text"]):
            return self.make_photo(prop)            # la tua proposta chiede una foto/immagine
        if not prop and random.random() < s.cfg.get("photo_share", 0.3):       # ogni tanto una FOTO assurda invece del video
            return self.make_photo()
        face = random.choice(self.faces())      # la stessa foto per l'idea e per il video
        try:
            desc = agent.describe_face(s, face)
        except Exception as e:
            desc = ""
            s.log(f"Descrizione della foto non riuscita: {e}")
        try:
            idea = agent.make_idea(s, prop, desc)
        except Exception:
            if prop:
                s.finish_proposal(prop["id"], status="failed")
            raise
        s.log(f"Idea{' (tua proposta)' if prop else ''}: {idea['title']}")
        s.think("idea", ("Ho letto la tua proposta e ne ho fatto: " if prop else "Nuova idea: ") + idea["title"],
                (idea["why"] + "\n\n" if idea.get("why") else "") + idea["description"] +
                (f"\n\n⏱️ Durata: {idea['seconds']} secondi" if idea["seconds"] != 10 else "") +
                "\n\n🎬 Scena 1: " + idea["clip1"] + "\n\n🎬 Scena 2: " + idea["clip2"] +
                "".join(f"\n\n🎬 Scena {i}: {c}" for i, c in enumerate(idea["extra"], 3)) +
                "\n\n#" + " #".join(idea["tags"]))
        if not cfg["enabled"]:
            return

        # 2) video
        out = self.render(idea, face)
        if out is None:         # spento a meta' lavoro
            return
        if self.nsfw_blocked(out, idea["title"], prop):
            return
        vid = s.add_video(idea["title"], idea["description"], idea["tags"], idea["clip1"],
                          "\n\n".join([idea["clip2"]] + idea["extra"]), out)
        if prop:
            s.finish_proposal(prop["id"], vid)
        s.log(f"Video #{vid} pronto: {idea['title']}")
        s.think("video", f"Video pronto: {idea['title']}", "È in coda sul telefono, aspetta il tuo giudizio.")
        self.errors = 0

    def nsfw_blocked(self, path, title, prop=None):
        """Filtro nudità: se nei fotogrammi c'e' nudo o roba sessuale, il file viene buttato e non arriva al telefono.
        Una tua proposta viene rifatta (al massimo 2 volte, poi la segno come non riuscita)."""
        s = self.store
        try:
            self.free_comfy()
            self.set("video", "Controllo che il video sia pulito...", 99)
            r = nsfw.check(path, s.cfg)
        except Exception as e:
            s.log(f"Filtro nudità non riuscito: {e}")
            return False
        if r["level"] not in ("suggestive", "explicit"):
            return False
        s.log(f"Filtro nudità: scartato «{title}» ({r['level']}): {r['reason']}")
        s.think("filtro", f"Ho scartato «{title}»", f"Il filtro nudità ha trovato contenuti non adatti ({r['level']}): {r['reason']}")
        try:
            os.remove(path)
        except OSError:
            pass
        if prop:
            k = f"nsfw_retry:{prop['id']}"
            n = int(s.kv_get(k) or 0) + 1
            s.kv_set(k, str(n))
            if n >= 3:
                s.finish_proposal(prop["id"], status="failed")
        return True

    def free_comfy(self):
        try:
            req = urllib.request.Request("http://127.0.0.1:8188/free", b'{"unload_models":true,"free_memory":true}',
                                         {"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:
            pass

    @staticmethod
    def wants_photo(text):
        t = text.lower()
        return bool(re.search(r"\b(immagin\w*|foto\w*|photo\w*|image\w*|picture\w*)\b", t)) and not re.search(r"\bvideo\b", t)

    def make_photo(self, prop=None):
        """Foto assurda (mucche in ufficio, rinoceronti volanti, te sulla luna...): Z-Image Turbo, ~15 s.
        Con 'with_me' la TUA testa viene incollata sopra lo sfondo assurdo, come nel fotogramma di partenza dei video.
        Bozza ora, HD solo se ti piace."""
        s = self.store
        faces = self.faces()
        try:
            idea = agent.make_photo_idea(s, prop, can_use_face=bool(faces))
        except Exception:
            if prop:
                s.finish_proposal(prop["id"], status="failed")
            raise
        s.log(f"Foto: {idea['title']}")
        s.think("foto", "Nuova foto assurda: " + idea["title"],
                (idea["why"] + "\n\n" if idea["why"] else "") + idea["description"] + "\n\n🖼️ Prompt: " + idea["prompt"])
        if not s.cfg["enabled"]:
            return
        self.set("video", "Genero la foto...", 30)
        src = None
        if idea["with_me"]:
            face = random.choice(faces)
            comp = self.start_frame({"scene": idea["scene"], "torso": idea["torso"], "mode": "photo"}, face)
            if comp != face:
                src = comp
            else:
                s.log("Foto con te: composizione non riuscita, la faccio senza di te")
        if not src:
            prefix = f"images/swipereel_p{int(time.time())}"
            r = subprocess.run([MAKE_IMAGE, "--prompt", idea["prompt"], "--ratio", "9:16", "--no-upscale", "--prefix", prefix],
                               capture_output=True, text=True, timeout=1500)
            src = next((l.split("OUTPUT", 1)[1].strip() for l in r.stdout.splitlines() if l.startswith("OUTPUT")), "")
            if not src or not os.path.exists(src):
                raise RuntimeError("foto non generata: " + " | ".join(r.stdout.strip().splitlines()[-3:]))
        out = os.path.join(VIDEOS, f"p_{int(time.time())}.png")
        shutil.copy(src, out)
        if self.nsfw_blocked(out, idea["title"], prop):
            return
        vid = s.add_video(idea["title"], idea["description"], idea["tags"], idea["prompt"], "", out, kind="photo")
        if prop:
            s.finish_proposal(prop["id"], vid)
        s.log(f"Foto #{vid} pronta: {idea['title']}")
        s.think("video", f"Foto pronta: {idea['title']}", "È in coda sul telefono, aspetta il tuo giudizio.")
        self.errors = 0

    def upscale_liked(self, v):
        """Bozza -> HD: Real-ESRGAN sul video gia' finito (audio e durata invariati). Solo per i video piaciuti."""
        s = self.store
        src = v["file"]
        if not src or not os.path.exists(src):
            s.set_hq(v["id"], src, ok=False)
            return
        photo = v.get("kind") == "photo"
        dst = os.path.splitext(src)[0] + ("_hd.png" if photo else "_hd.mp4")
        if os.path.exists(dst):
            os.remove(dst)
        s.think("hd", f"Alta qualità: {v['title']}", ("Ti è piaciuto" if v.get("status") == "liked" else "Hai premuto Scarica")
                + ": lo rifaccio in HD (da bozza a 1080p).")
        self.set("video", f"Alta qualità: {v['title']}", 0)
        try:
            if photo:
                r = subprocess.run([UPSCALE_IMG, src, dst], capture_output=True, text=True, timeout=900)
                out = dst if r.returncode == 0 and os.path.exists(dst) else None
                if not out:
                    raise RuntimeError("upscale foto fallito: " + " | ".join(r.stdout.strip().splitlines()[-3:]))
            else:
                out = self.run_long([UPSCALE, src, dst], dst)
        except Exception as e:
            s.log(f"HD fallito per #{v['id']}: {e}")
            s.set_hq(v["id"], src, ok=False)           # non riprovo all'infinito: resta la bozza
            return
        if out is None:                                 # spento a meta' lavoro: riprova dopo
            return
        s.set_hq(v["id"], out)
        with contextlib.suppress(FileNotFoundError):
            os.remove(src)
        s.log(f"HD pronto #{v['id']}: {v['title']}")

    def start_frame(self, idea, face):
        """Fotogramma di partenza: la TUA testa (ritagliata dal muro della foto) sopra l'ambiente della gag, senza
        vestiti ne' sfondo originali. Cosi' LTX parte gia' nella scena giusta e la faccia resta la tua.
        Se qualcosa non va, ripiega sulla foto originale."""
        s, cfg = self.store, self.store.cfg
        scene = (idea.get("scene") or "").strip()
        if not scene:
            return face
        try:
            os.makedirs(CUTS, exist_ok=True)
            cut = os.path.join(CUTS, os.path.splitext(os.path.basename(face))[0] + ".png")
            if not os.path.exists(cut):
                r = subprocess.run([PY, "-I", COMPOSE, "cutout", face, cut], capture_output=True, text=True, timeout=120)
                frac = float(r.stdout.split("frac=")[1].split()[0]) if "frac=" in r.stdout else 0
                if r.returncode != 0 or not 0.15 < frac < 0.85:     # sfondo non uniforme: ritaglio inaffidabile
                    if os.path.exists(cut):
                        os.remove(cut)
                    raise RuntimeError(f"ritaglio non affidabile ({r.stderr.strip()[-80:] or frac})")
            self.set("idea", "Genero lo sfondo della scena...")
            prefix = f"images/swipereel_{int(time.time())}"
            r = subprocess.run([MAKE_IMAGE, "--prompt", scene + (", empty room with nobody in it" if re.search(r"room|kitchen|office|shop|store|bath|class|studio|garage|lab|bar\b|house|hall", scene, re.I)
                                       else ", empty place with nobody in it") + ", no people, no hands, no phone, vertical photo, natural light, "
                                "shallow depth of field, detailed", "--ratio", "9:16", "--no-upscale", "--prefix", prefix],
                               capture_output=True, text=True, timeout=1200)
            bg = next((l.split("OUTPUT", 1)[1].strip() for l in r.stdout.splitlines() if l.startswith("OUTPUT")), "")
            if not bg or not os.path.exists(bg):
                raise RuntimeError("sfondo non generato")
            out = os.path.join(CUTS, f"start_{int(time.time())}.png")
            subprocess.run([PY, "-I", COMPOSE, "paste", cut, bg, out, ("none" if self.store.cfg.get("engine", "h3") == "h3" else ",".join(str(c) for c in idea.get("torso", (40, 40, 50)))), idea.get("mode", "video")],
                           check=True, capture_output=True, timeout=120)
            s.think("scena", "Preparo il fotogramma di partenza", f"Ambiente: {scene}\nLa tua testa è ritagliata dal muro della foto "
                    "e messa sopra l'ambiente, con un busto sagomato del colore del vestito scelto: così il video parte con un corpo vero.")
            return out
        except Exception as e:
            s.log(f"Fotogramma di partenza non composto ({e}): uso la foto originale")
            return face

    def render(self, idea, face):
        cfg = self.store.cfg
        start = self.start_frame(idea, face)
        if not self.store.cfg["enabled"]:
            return None
        self.store.think("render", "Passo a MiniMax H3: genero il video" if cfg.get("engine", "h3") == "h3" else "Passo a LTX: genero il video",
                         f"Foto usata: {os.path.basename(face)}{' (composta con la scena)' if start != face else ''}\nDurata: {idea['seconds']} s, {cfg['width']}x{cfg['height']}. "
                         "Scarico Qwen dalla GPU e accendo ComfyUI.")
        out = os.path.join(VIDEOS, f"v_{int(time.time())}.mp4")
        clips = [idea["clip1"], idea["clip2"]] + list(idea["extra"])
        if cfg.get("engine", "h3") == "h3":
            # MiniMax H3 fa fino a 15 s in un colpo solo: raggruppo le scene da 5 s a blocchi di 3 in un unico copione a tempi
            blocks = []
            for i in range(0, len(clips), 3):
                grp = clips[i:i + 3]
                blocks.append("Timeline (the same person from the start image throughout, consistent face and hair):\n" + "\n".join(
                    f"[{5 * k}s-{5 * (k + 1)}s] {c}" for k, c in enumerate(grp)) + closing(idea) + ID_LOCK)
            cmd = [PY, "-I", LONG, "--engine", "h3", "--image", start, "--seconds", str(idea["seconds"]),
                   "--width", str(cfg["width"]), "--height", str(cfg["height"]), "--audio", "keep",
                   "--prompt", "Use the provided start image as the first frame. " + blocks[0],
                   *[a for b in blocks[1:] for a in ("--part", "Continue seamlessly from the previous shot. " + b)], "--out", out]
        else:
            cmd = [PY, "-I", LONG, "--image", start, "--seconds", str(idea["seconds"]),
                   "--width", str(cfg["width"]), "--height", str(cfg["height"]), "--audio", "keep",
                   "--prompt", "Use the provided start image as the first frame. " + idea["clip1"] + closing(idea) + ID_LOCK,
                   *[a for c in clips[1:]
                     for a in ("--part", "Continue seamlessly from the previous shot. " + c + closing(idea) + ID_LOCK)], "--out", out]
        res = self.run_long(cmd, out)
        if res and start != face:
            self.trim_intro(res)
        return res

    def trim_intro(self, path, secs=0.25):
        """Toglie il primo quarto di secondo: il busto di partenza e' una sagoma piatta che LTX trasforma in vestito
        nei primi fotogrammi, e in loop si vedrebbe a ogni giro."""
        tmp = path + ".trim.mp4"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(secs), "-i", path, "-c:v", "libx264", "-crf", "17",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp],
                           capture_output=True, text=True, timeout=300)
        if r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 20000:
            os.replace(tmp, path)
        else:
            self.store.log("Taglio dell'intro non riuscito: " + r.stderr.strip()[-100:])
            if os.path.exists(tmp):
                os.remove(tmp)

    # -- montaggio di un video esistente --------------------------------------------------------
    def probe(self, path):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
                            "-of", "json", path], capture_output=True, text=True)
        d = json.loads(r.stdout)
        return float(d["format"]["duration"]), any(x.get("codec_type") == "audio" for x in d["streams"])

    def edit_proposal(self, prop):
        s = self.store
        try:
            dur, has_audio = self.probe(prop["source"])
            self.set("idea", "Qwen pianifica il montaggio...")
            plan = agent.make_edit_plan(s, prop, dur)
            s.log(f"Montaggio: {plan['title']} ({'ri-rendering AI' if plan['restyle_prompt'] else 'solo montaggio'})")
            s.think("montaggio", "Piano di montaggio: " + plan["title"],
                    f"Tua richiesta: {prop['text']}\n\n" + json.dumps(plan, ensure_ascii=False, indent=1))
            out = self.render_edit(plan, prop["source"], has_audio)
        except Exception:
            s.finish_proposal(prop["id"], status="failed")
            raise
        if out is None:
            return
        vid = s.add_video(plan["title"], plan["description"], ["edit"], prop["text"], json.dumps(plan, ensure_ascii=False), out)
        s.finish_proposal(prop["id"], vid)
        s.log(f"Video montato #{vid} pronto: {plan['title']}")
        self.errors = 0

    def render_edit(self, plan, src, has_audio):
        ts = int(time.time())
        out = os.path.join(VIDEOS, f"v_{ts}_edit.mp4")
        tmp = os.path.join(VIDEOS, f"tmp_{ts}")
        os.makedirs(tmp, exist_ok=True)
        try:
            dur = max(1.0, plan["trim_end"] - plan["trim_start"])
            self.set("video", "Taglio il video...", 5)
            trimmed = os.path.join(tmp, "trim.mp4")      # ricodifica quasi senza perdite: taglio preciso
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{plan['trim_start']:.2f}", "-t", f"{dur:.2f}", "-i", src,
                            "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", trimmed], check=True)
            if plan["restyle_prompt"]:                   # ri-disegna il video con LTX seguendo il movimento originale
                landscape = False
                try:
                    w, h = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                           "stream=width,height", "-of", "csv=p=0", trimmed], capture_output=True,
                                          text=True).stdout.strip().split(",")
                    landscape = int(w) > int(h)
                except Exception:
                    pass
                cmd = [PY, "-I", LONG, "--src-video", trimmed, "--src-audio", "keep", "--prompt", plan["restyle_prompt"],
                       "--strength", str(plan["strength"]), "--seconds", str(min(dur, 15)),
                       "--width", "1024" if landscape else "576", "--height", "576" if landscape else "1024",
                       "--speed", str(plan["speed"]), "--upscale", plan["upscale"], "--out", out]
                if plan["fade"]:
                    cmd.append("--fade")
                if plan["overlay_title"]:
                    cmd += ["--title", plan["overlay_title"]]
                if plan["narration"]:
                    cmd += ["--narration", plan["narration"]] + (["--subtitles"] if plan["subtitles"] else [])
                return self.run_long(cmd, out)
            return self.ffmpeg_edit(plan, trimmed, dur, has_audio, out, tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def ffmpeg_edit(self, plan, trimmed, dur, has_audio, out, tmp):
        sp = plan["speed"]
        fdur = dur / sp
        vf, af = [], []
        if sp != 1.0:
            vf.append(f"setpts=PTS/{sp:.3f}")
            af.append(f"atempo={sp:.3f}")
        if plan["fade"]:
            vf += ["fade=t=in:st=0:d=0.4", f"fade=t=out:st={max(0.0, fdur - 0.5):.2f}:d=0.5"]
            af += ["afade=t=in:st=0:d=0.4", f"afade=t=out:st={max(0.0, fdur - 0.5):.2f}:d=0.5"]
        if plan["overlay_title"]:
            tf = os.path.join(tmp, "title.txt")
            open(tf, "w").write(plan["overlay_title"])
            vf.append(f"drawtext=fontfile={FONT}:textfile={tf}:fontsize=h/18:fontcolor=white:borderw=4:bordercolor=black:"
                      f"x=(w-text_w)/2:y=h*0.12:enable='between(t,0.3,{max(1.0, fdur - 0.3):.2f})'")
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", trimmed]
        narr = None
        if plan["narration"] and os.path.exists(EDGE):
            narr = os.path.join(tmp, "voce.mp3")
            subprocess.run([EDGE, "--voice", "it-IT-DiegoNeural", "--text", plan["narration"], "--write-media", narr],
                           check=True, capture_output=True)
            cmd += ["-i", narr]
        self.set("video", "Montaggio...", 60)
        fc = ["[0:v]" + ",".join(vf or ["null"]) + "[v]"]
        if narr:        # voce sopra l'audio originale abbassato
            base = ("[0:a]" + ",".join(af + ["volume=0.35"]) + "[o];[o][1:a]amix=inputs=2:duration=first:normalize=0[a0]"
                    if has_audio else "[1:a]anull[a0]")
            fc.append(base + ";[a0]loudnorm=I=-16:TP=-1.5[a]")
        elif has_audio:
            fc.append("[0:a]" + ",".join(af + ["loudnorm=I=-16:TP=-1.5"]) + "[a]")
        cmd += ["-filter_complex", ";".join(fc), "-map", "[v]"] + (["-map", "[a]"] if (narr or has_audio) else ["-an"])
        cmd += ["-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out]
        subprocess.run(cmd, check=True, capture_output=True)
        return out

    def run_long(self, cmd, out):
        self.set("video", "Avvio LTX...", 0)
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     start_new_session=True)
        stop = threading.Event()
        killed = []

        def watchdog():             # interruttore spento = ferma subito, la GPU serve a te
            while not stop.is_set():
                if not self.store.cfg["enabled"] and self.proc and self.proc.poll() is None:
                    killed.append(1)
                    self.kill()
                    return
                time.sleep(1)
        threading.Thread(target=watchdog, daemon=True).start()
        tail, outfile = [], None
        for line in self.proc.stdout:
            line = line.rstrip()
            tail = (tail + [line])[-25:]
            if line.startswith("PROGRESS "):
                parts = line.split(" ", 2)
                try:
                    self.set("video", parts[2] if len(parts) > 2 else "", int(float(parts[1])))
                except ValueError:
                    pass
            elif line.startswith("OUTPUT "):
                outfile = line[7:].strip()
        rc = self.proc.wait()
        stop.set()
        self.proc = None
        if killed:
            self.store.log("Generazione interrotta (interruttore spento)")
            return None
        path = outfile if outfile and os.path.exists(outfile) else out
        if rc != 0 or not os.path.exists(path) or os.path.getsize(path) < 20000:
            raise RuntimeError("LTX fallito: " + " | ".join(tail[-4:]))
        if path != out:
            shutil.move(path, out)
        return out

    def kill(self):
        p = self.proc
        if not p:
            return
        try:
            os.killpg(p.pid, signal.SIGTERM)       # long_video ripulisce da solo ComfyUI
            p.wait(timeout=25)
        except Exception:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
