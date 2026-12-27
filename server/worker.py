"""Il ciclo che non si ferma mai: idea (Qwen) -> video (LTX) -> coda da giudicare. Si comanda con cfg['enabled']."""
import contextlib, glob, json, mimetypes, os, random, re, shutil, signal, subprocess, textwrap, threading, time, urllib.request

import agent
import music
import nsfw
import stt
import trends
from store import FACES, VIDEOS, CHARACTERS

LTX_TOOLS = os.path.expanduser(os.environ.get("LTX_TOOLS", "~/ltx-tools"))
LONG = os.path.join(LTX_TOOLS, "long_video.py")             # gestisce da solo coda GPU, VRAM, ComfyUI
PY = os.path.expanduser(os.environ.get("COMFY_PY", "~/comfyui-venv/bin/python"))
EDGE = os.path.join(LTX_TOOLS, "venv_tts/bin/edge-tts")     # voce narrante (facoltativa)
UPSCALE = os.path.join(LTX_TOOLS, "upscale_video.sh")
UPSCALE_IMG = os.path.join(LTX_TOOLS, "upscale_image.sh")
# stesso modello per video (e' il predefinito di upscale_video.py) e foto
UPSCALE_MODEL = os.path.expanduser("~/ComfyUI/models/upscale_models/4xNomos2_realplksr_dysample.pth")
MAKE_IMAGE = os.path.join(LTX_TOOLS, "make_image.sh")        # Z-Image Turbo (sfondi)
COMPOSE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compose.py")
CUTS = os.path.join(os.path.dirname(FACES), "cutouts")
OLD_HD = os.path.join(os.path.dirname(FACES), "vecchi_hd")    # i vecchi HD a 608x1080, dopo il rifacimento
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


def timer_wants(timer, now=None):
    """Acceso (True) o spento (False) secondo il timer; None se il timer e' disattivato. Vale anche a cavallo di mezzanotte."""
    if not timer.get("on"):
        return None
    t, start, stop = time.strftime("%H:%M", time.localtime(now)), timer["start"], timer["stop"]
    return start <= t < stop if start < stop else (t >= start or t < stop)


def timer_next(timer, now=None):
    want = timer_wants(timer, now)
    if want is None:
        return ""
    return f"si spegne alle {timer['stop']}" if want else f"si accende alle {timer['start']}"


class Worker(threading.Thread):
    def __init__(self, store):
        super().__init__(daemon=True, name="worker")
        self.store = store
        self.state = {"phase": "spento", "detail": "", "progress": 0, "since": time.time()}
        self.proc = None
        self.errors = 0
        self.timer_lock = threading.Lock()
        self.comment_wait = 0                       # dopo un errore il commento si riprova piu' tardi

    # -- timer di accensione/spegnimento -----------------------------------------------
    def set_timer(self, timer):
        """Salva il timer senza cambiare subito l'interruttore: scatta al prossimo orario."""
        with self.timer_lock:
            want = timer_wants(timer)
            self.store.kv_set("timer_state", "" if want is None else "on" if want else "off")
            self.store.cfg["timer"] = timer
            self.store.save_cfg()

    def timer_step(self, now=None):
        """Scatta solo quando si entra o si esce dall'orario: tra uno scatto e l'altro comanda l'interruttore."""
        s = self.store
        with self.timer_lock:
            want = timer_wants(s.cfg["timer"], now)
            if want is None:
                return
            state = "on" if want else "off"
            if s.kv_get("timer_state") == state:      # salvato su disco: recupera lo scatto perso a PC spento
                return
            s.kv_set("timer_state", state)
            if s.cfg["enabled"] != want:
                s.cfg["enabled"] = want
                s.save_cfg()
                s.log("⏰ Timer: agente " + ("ACCESO" if want else "SPENTO"))

    def timer_loop(self):
        while True:                                    # thread a parte: deve scattare anche mentre genera un video
            try:
                self.timer_step()
            except Exception as e:
                self.store.log(f"Timer: {e}")
            time.sleep(5)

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
        threading.Thread(target=self.timer_loop, daemon=True).start()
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
        if hq:                                      # piaciuti e bozze passano in alta qualita' prima di generare altro
            return self.upscale_liked(hq)
        src = s.next_source() if time.time() >= self.comment_wait else None
        if src:                                     # un link incollato da te: scrivo il commento
            return self.comment_source(src)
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
        self.set("idea", "L'agente sta inventando una gag...")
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
            self.set("idea", "L'agente sta inventando una gag...")
        prop = s.next_proposal()        # le proposte dell'utente passano davanti a tutto
        copy_audio, copy_desc, copy_dur = "", "", 0.0
        if prop and prop.get("source") and prop.get("type") == "copia":
            # "Copia con me": copia esatta del video (stessa scena, stesso ballo, stesso audio) con te protagonista
            copy_audio = prop["source"]                 # il video finale terra' l'audio originale del video copiato
            if not os.path.exists(prop["source"]):
                s.finish_proposal(prop["id"], status="failed")
                raise RuntimeError("Il video da copiare non esiste piu'")
            try:
                self.set("idea", "Guardo il video da copiare...")
                desc = agent.describe_video(s, prop["source"], copy=True)
                try:
                    dur = self.probe(prop["source"])[0]
                except Exception:
                    dur = 10.0
                try:
                    heard = stt.transcribe(prop["source"])[:300]
                except Exception as e:
                    heard = ""
                    s.log(f"Audio del video da copiare non trascritto: {e}")
                agent.learn_from_video(s, desc, heard)
                copy_desc, copy_dur = desc, max(3.0, min(60.0, float(dur)))
                s.log(f"Copia video #{prop['id']} ({copy_dur:.1f}s): {desc[:100]}")
                prop["text"] = "Copia con me del video allegato"
                prop["source"] = ""
            except Exception:
                s.finish_proposal(prop["id"], status="failed")
                raise
        if prop and prop.get("source"):                      # proposta di MONTAGGIO di un video esistente
            if os.path.exists(prop["source"]):
                return self.edit_proposal(prop)
            s.finish_proposal(prop["id"], status="failed")
            raise RuntimeError("Il video da modificare non esiste piu'")
        if prop and not prop.get("source"):                  # richiesta di un video preciso oppure indicazione generale?
            if prop.get("type") == "photo":
                return self.make_photo(prop)            # proposta esplicita per una foto
            if prop.get("type") != "copia":             # "copia con me": e' un video preciso, non un'indicazione generale
                try:
                    verdict = agent.classify_proposal(s, prop["text"])
                except Exception as e:
                    s.log(f"Classificazione proposta fallita: {e}")
                    verdict = {"general": False}
                if verdict.get("general"):
                    return self.save_preference(prop, verdict)
        if prop and not prop.get("source") and self.wants_photo(prop["text"]):
            return self.make_photo(prop)            # la tua proposta chiede una foto/immagine
        if not prop and random.random() < s.cfg.get("photo_share", 0.3):       # ogni tanto una FOTO assurda invece del video
            return self.make_photo()
        # protagonista sei TU; ogni tanto il cane. Mai persone inventate al posto tuo.
        dog, mode = self.dog_mode(prop)
        if prop and prop.get("type") == "copia" and mode == "star":
            mode = "cameo"                          # copia con me: protagonista sempre l'utente
        face = None if mode == "star" else random.choice(self.faces())      # la stessa foto per l'idea e per il video
        desc = ""
        if face:
            try:
                desc = agent.describe_face(s, face)
            except Exception as e:
                s.log(f"Descrizione della foto non riuscita: {e}")
        try:
            if copy_desc:
                idea = agent.make_copy_idea(copy_desc, desc, face, copy_dur, copy_audio)
            else:
                idea = agent.make_dog_idea(s, dog, prop) if mode == "star" else agent.make_idea(s, prop, desc)
        except Exception:
            if prop:
                s.finish_proposal(prop["id"], status="failed")
            raise
        if copy_audio and not idea.get("copy_audio"):
            idea["copy_audio"] = copy_audio
        s.log(f"Idea{' (tua proposta)' if prop else ''}: {idea['title']}")
        tags = lambda: " #".join(idea["tags"])
        plan_lines = [("⏱️ Durata: " + str(idea["seconds"]) + " secondi (copia esatta del video originale, stessi tempi)" if idea.get("copy_video")
                       else "⏱️ Durata: " + str(idea["seconds"]) + " secondi (" + str(2 + len(idea["extra"])) + " scene da 5 s)"),
                      ("✍️ Testo meme VERO (lo scrivo col PC, ffmpeg): «" + idea["meme_text"] + "» in alto"
                       if idea.get("meme_text") and idea.get("meme_position") != "bottom"
                       else "✍️ Testo meme VERO (lo scrivo col PC, ffmpeg): «" + idea["meme_text"] + "» in basso"
                       if idea.get("meme_text") else "✍️ Testo a schermo: nessuno"),
                      ("🎵 Audio: l'audio ORIGINALE del video copiato" if idea.get("copy_audio") else
                       ("🎵 Canzone VERA: " + (idea.get("music_track") or idea.get("music_query")) +
                        (" (dalla libreria)" if idea.get("music_track") else " (la scarico dalla ricerca)")
                        if (idea.get("music_track") or idea.get("music_query")) else "🎵 Musica: audio generato dal modello")),
                      "👥 Persone secondarie: " + (", ".join(
                          (s.get_character(c) or {}).get("name", str(c)) for c in idea.get("characters", [])) or "nessuna")]
        s.think("idea", ("Ho letto la tua proposta e ne ho fatto: " if prop else "Nuova idea: ") + idea["title"],
                "\n".join(plan_lines) + "\n\n" +
                (idea["why"] + "\n\n" if idea.get("why") else "") + idea["description"] +
                "\n\n🎬 Scena 1: " + idea["clip1"] + "\n\n🎬 Scena 2: " + idea["clip2"] +
                "".join(f"\n\n🎬 Scena {i}: {c}" for i, c in enumerate(idea["extra"], 3)) +
                "\n\n" + tags())
        s.think("piano", "Piano completo del video: " + idea["title"],
                "\n".join(plan_lines) +
                "\n\n🎬 Timeline:\n" + "\n\n".join(
                    f"[{i * 5}-{i * 5 + 5}s] {c}" for i, c in enumerate([idea["clip1"], idea["clip2"]] + idea["extra"])) +
                "\n\n🛠️ Post-produzione ffmpeg: " +
                ("nessuna post-produzione: copia del video con l'audio originale" if idea.get("copy_video") else
                 ("tengo l'audio originale del video copiato" if idea.get("copy_audio") else
                  ("sostituisco l'audio con la canzone vera" if (idea.get("music_track") or idea.get("music_query")) else "audio del modello invariato"))) +
                ("; brucio il testo meme nel video" if idea.get("meme_text") else "") +
                "; poi lo porto subito in HD 1080p")
        if not cfg["enabled"]:
            return

        # 2) video
        out = self.render(idea, face)
        if out is None:         # spento a meta' lavoro
            return
        if self.nsfw_blocked(out, idea["title"], prop):
            return
        vid = s.add_video(idea["title"], idea["description"], idea["tags"], idea["clip1"],
                          "\n\n".join([idea["clip2"]] + idea["extra"]), out, plan=idea)
        if prop:
            s.finish_proposal(prop["id"], vid)
        s.log(f"Video #{vid} pronto: {idea['title']}")
        s.think("video", f"Video pronto: {idea['title']}", "È in coda sul telefono, aspetta il tuo giudizio.")
        self.errors = 0

    def save_preference(self, prop, verdict):
        """Una proposta che e' un'indicazione generale ("voglio video con i phonk", "usa canzoni di natale") finisce nelle
        istruzioni dell'agente: vale per OGNI video futuro, non crea un video singolo."""
        s = self.store
        inst = verdict["instruction"]
        old = (s.cfg.get("notes") or "").strip()
        if inst.lower() not in old.lower():
            s.cfg["notes"] = (old + "\n" + inst).strip()[-3000:]
            s.save_cfg()
        s.finish_proposal(prop["id"], status="done")
        s.log(f"Indicazione salvata: {inst}")
        s.think("preferenze", "Nuova indicazione per i tuoi video: " + inst,
                (verdict.get("reply") + "\n\n" if verdict.get("reply") else "") +
                "Da ora l'agente segue questa indicazione in ogni video e quando sceglie le canzoni. È scritta anche nelle "
                "impostazioni del PC (Indicazioni per l'agente).")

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
        Bozza ora, HD subito dopo."""
        s = self.store
        dog, mode = self.dog_mode(prop)
        if mode == "star":
            return self.make_dog_photo(dog, prop)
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
            comp = self.start_frame({"scene": idea["scene"], "torso": idea["torso"], "mode": "photo",
                                     "characters": idea.get("characters", [])}, face)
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
        if idea.get("meme_text"):
            self.apply_meme_text(out, idea["meme_text"], idea.get("meme_position", "top"))
        if self.nsfw_blocked(out, idea["title"], prop):
            return
        vid = s.add_video(idea["title"], idea["description"], idea["tags"], idea["prompt"], "", out, kind="photo", plan=idea)
        if prop:
            s.finish_proposal(prop["id"], vid)
        s.log(f"Foto #{vid} pronta: {idea['title']}")
        s.think("video", f"Foto pronta: {idea['title']}", "È in coda sul telefono, aspetta il tuo giudizio.")
        self.errors = 0

    def dog_mode(self, prop=None):
        """(cane, "star" | "cameo" | "none"): il cane non deve stare in tutti i video e le foto."""
        s = self.store
        dog = next((c for c in s.characters() if c.get("photo") and re.search(r"\bcane\b", c["name"], re.I)), None)
        if not dog:
            return None, "none"
        if prop:            # una tua proposta: il cane c'e' solo se lo nomini
            t = prop["text"].lower()
            if not re.search(r"\b(cane|cagnolino|cagnetto|doggy|dog)\b", t) or re.search(r"senza (il |un )?(mio )?cane", t):
                return dog, "none"
            return dog, "cameo" if re.search(r"secondari|sullo sfondo", t) else "star"
        r, star = random.random(), s.cfg.get("dog_share", 0.3)
        return dog, "star" if r < star else "cameo" if r < star + s.cfg.get("dog_cameo", 0.25) else "none"

    def text_image(self, prompt):
        r = subprocess.run([MAKE_IMAGE, "--prompt", prompt, "--ratio", "9:16", "--no-upscale", "--prefix",
                            f"images/swipereel_{int(time.time())}"], capture_output=True, text=True, timeout=1200)
        out = next((l.split("OUTPUT", 1)[1].strip() for l in r.stdout.splitlines() if l.startswith("OUTPUT")), "")
        return out if out and os.path.exists(out) else ""

    def make_dog_photo(self, dog, prop=None):
        """Foto col cane vero: immagine nuova generata da H3 partendo dalla sua foto (dog_portrait), senza collage."""
        s = self.store
        try:
            idea = agent.make_dog_idea(s, dog, prop)
            s.log(f"Foto: {idea['title']}")
            if not s.cfg["enabled"]:
                return
            self.set("video", "Genero la foto...", 30)
            frame = self.dog_frame(idea)
            if not frame:
                raise RuntimeError("fotogramma del cane non composto")
            prompt, src = idea["scene"], frame
        except Exception:
            if prop:
                s.finish_proposal(prop["id"], status="failed")
            raise
        out = os.path.join(VIDEOS, f"p_{int(time.time())}.png")
        shutil.copy(src, out)
        if idea.get("meme_text"):
            self.apply_meme_text(out, idea["meme_text"], "top")
        if self.nsfw_blocked(out, idea["title"], prop):
            return
        vid = s.add_video(idea["title"], idea["description"], idea["tags"], prompt, "", out, kind="photo", plan=idea)
        if prop:
            s.finish_proposal(prop["id"], vid)
        s.log(f"Foto #{vid} pronta: {idea['title']}")
        s.think("video", f"Foto pronta: {idea['title']}", "È in coda sul telefono, aspetta il tuo giudizio.")
        self.errors = 0

    def comment_source(self, src):
        """Video incollato da te (TikTok/Shorts): l'AI lo guarda e propone un commento, che giudichi con lo swipe."""
        s = self.store
        self.free_comfy()
        self.set("idea", "Guardo il video e scrivo il commento...", 10)
        if not src["file"] or not os.path.exists(src["file"]):
            s.set_comment(src["id"], "", "dropped")
            s.set_status(src["id"], "failed")
            return
        try:
            comment = agent.comment_on_video(s, src["file"], src["title"])
        except Exception as e:
            comment, error = "", str(e)
        else:
            error = "risposta vuota"
        if not comment:          # di solito e' la scheda video occupata: il video resta, riprovo tra 5 minuti
            self.comment_wait = time.time() + 300
            s.log(f"Commento non riuscito per #{src['id']} ({error[:120]}): riprovo tra 5 minuti")
            return
        s.set_comment(src["id"], comment, "pending")
        s.log(f"Commento pronto per #{src['id']}: {comment[:80]}")
        s.think("commento", f"Commento per il video #{src['id']}", comment)

    def upscale_liked(self, v):
        """Bozza -> HD: Nomos2 4x sul video gia' finito (audio e durata invariati). Per piaciuti e bozze da giudicare."""
        s = self.store
        src = v["file"]
        if not src or not os.path.exists(src):
            s.fail_hq(v["id"])
            return
        photo = v.get("kind") == "photo"
        dst = os.path.splitext(src)[0] + ("_hd.png" if photo else "_hd.mp4")
        if os.path.exists(dst):
            os.remove(dst)
        s.think("hd", f"Alta qualità: {v['title']}", ("Ti è piaciuto: lo" if v.get("status") == "liked" else "Bozza pronta: la")
                + " porto in HD (1080p), così è pronta da condividere.")
        self.set("video", f"Alta qualità: {v['title']}", 0)
        try:
            if photo:
                r = subprocess.run([UPSCALE_IMG, src, dst, "--model", UPSCALE_MODEL], capture_output=True, text=True, timeout=900)
                out = dst if r.returncode == 0 and os.path.exists(dst) else None
                if not out:
                    raise RuntimeError("upscale foto fallito: " + " | ".join(r.stdout.strip().splitlines()[-3:]))
            else:
                out = self.run_long([UPSCALE, src, dst], dst)
        except Exception as e:
            s.log(f"HD fallito per #{v['id']}: {e}")
            if "VRAM resta occupata" in str(e):         # la scheda video e' di qualcun altro: riprovo, non segno fallito
                return self.sleep(60)
            if (s.get(v["id"]) or {}).get("file") == src and os.path.exists(src):
                s.fail_hq(v["id"])                      # non riprovo all'infinito: resta la bozza
            return                                      # votata a meta' lavoro: riprova al giro dopo
        if out is None:                                 # spento a meta' lavoro: riprova dopo
            return
        self.errors = 0
        if not os.path.exists(src):                     # il voto sta spostando o cancellando il file
            time.sleep(1)
        while not s.set_hq(v["id"], out, was=src):
            now = s.get(v["id"]) or {}
            if now.get("status") not in ("liked", "pending") or now.get("deleted") or now.get("file") in (None, src):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(out)                      # scartata nel frattempo: l'HD non serve
                return
            src = now["file"]                           # piaciuta: l'HD la segue nei preferiti
            out = shutil.move(out, os.path.join(os.path.dirname(src), os.path.basename(out)))
        with contextlib.suppress(FileNotFoundError):
            if src.endswith("_hd.mp4"):                 # rifacimento di un vecchio HD: lo tengo da parte
                os.makedirs(OLD_HD, exist_ok=True)
                shutil.move(src, os.path.join(OLD_HD, os.path.basename(src)))
            else:
                os.remove(src)
        s.log(f"HD pronto #{v['id']}: {v['title']}")

    def pet_cutouts(self, idea):
        """Ritagli (dalla foto vera) dei personaggi secondari scelti per la gag."""
        out = []
        for cid in idea.get("characters", [])[:1]:
            c = self.store.get_character(cid) or {}
            src = os.path.join(CHARACTERS, c.get("photo") or "-")
            if not os.path.isfile(src):
                continue
            cut = os.path.join(CUTS, os.path.splitext(c["photo"])[0] + ".png")
            try:
                os.makedirs(CUTS, exist_ok=True)
                if not os.path.exists(cut):
                    subprocess.run([PY, "-I", COMPOSE, "subject", src, cut], check=True, capture_output=True, timeout=900)
                out.append((c, cut))
            except Exception as e:
                self.store.log(f"Ritaglio di {c.get('name')} non riuscito: {e}")
        return out

    def dog_portrait(self, dog, scene, outfit="", small=False):
        """Immagine nuova col cane vero, senza ritagli ne' collage: H3 parte dalla sua foto e cambia la scena attorno,
        poi tengo l'ultimo fotogramma. Provato il 23/12: a inquadratura ferma il cane resta lui."""
        photo = os.path.join(CHARACTERS, dog.get("photo") or "-")
        if not os.path.isfile(photo):
            return None
        os.makedirs(CUTS, exist_ok=True)
        ref = os.path.join(CUTS, os.path.splitext(dog["photo"])[0] + "_ref.png")     # ritaglio verticale sul cane
        if not os.path.exists(ref):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", photo, "-vf",
                            "scale=576:1024:force_original_aspect_ratio=increase,crop=576:1024", ref], check=True, timeout=120)
        stem = os.path.join(CUTS, f"start_{int(time.time())}")
        framing = ("The camera pulls back until the dog is small in the bottom right corner, and behind it appears: " + scene
                   if small else "The dog and the camera stay still, same close-up framing; only the background changes into: " + scene)
        prompt = ("Use the provided start image as the first frame: a real dog. Keep this EXACT same dog: " +
                  (dog.get("description") or "") + ". No new spots or patches, blank harness with no letters, no text anywhere. " +
                  framing + ". Bright soft light on the fur." + (" The dog now wears " + outfit + ", eyes fully visible." if outfit else ""))
        clip = stem + ".mp4"
        res = self.run_long([PY, "-I", LONG, "--engine", "h3", "--image", ref, "--seconds", "5", "--width", "576", "--height", "1024",
                             "--audio", "keep", "--prompt", prompt, "--out", clip], clip)
        if not res:
            return None
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.3", "-i", res, "-frames:v", "1", stem + ".png"], check=True, timeout=120)
        os.remove(res)
        return stem + ".png"

    def dog_frame(self, idea):
        """Primo fotogramma dei video (e foto) col cane protagonista."""
        dog = self.store.get_character(idea["characters"][0]) if idea.get("characters") else None
        if not dog:
            return None
        idea["pet_lock"] = (" The dog stays EXACTLY the same dog in every moment (" + (dog.get("description") or "") +
                            "); never a different dog, never two dogs.")
        return self.dog_portrait(dog, idea["scene"], idea.get("outfit", ""))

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
            photo = idea.get("mode") == "photo"
            pets = self.pet_cutouts(idea)
            if pets:      # il cane viene incollato dalla foto vera: lo sfondo non deve disegnarne un altro
                scene = ", ".join(p for p in scene.split(",") if not re.search(r"\b(dogs?|pupp(y|ies)|cane)\b", p, re.I)) or "colorful absurd place"
            prefix = f"images/swipereel_{int(time.time())}"
            if pets:
                extra = ", no dogs, no people, no hands, no phone"
            elif idea.get("characters"):
                extra = ", include the secondary characters, no other people, no hands, no phone"
            else:
                extra = ", no people, no hands, no phone"
            if photo:
                extra += ", the funny subject is big and placed in the upper third of the frame"
            elif not idea.get("characters") and re.search(r"room|kitchen|office|shop|store|bath|class|studio|garage|lab|bar\b|house|hall", scene, re.I):
                extra += ", empty room"
            scene_prompt = scene + extra + ", no text, no signs, no letters, vertical photo, natural light, shallow depth of field, detailed"
            r = subprocess.run([MAKE_IMAGE, "--prompt", scene_prompt, "--ratio", "9:16", "--no-upscale", "--prefix", prefix],
                               capture_output=True, text=True, timeout=1200)
            bg = next((l.split("OUTPUT", 1)[1].strip() for l in r.stdout.splitlines() if l.startswith("OUTPUT")), "")
            if not bg or not os.path.exists(bg):
                raise RuntimeError("sfondo non generato")
            out = os.path.join(CUTS, f"start_{int(time.time())}.png")
            torso = ("none" if self.store.cfg.get("engine", "h3") == "h3"
                     else ",".join(str(c) for c in idea.get("torso", (40, 40, 50))))
            subprocess.run([PY, "-I", COMPOSE, "paste", cut, bg, out, torso, ("photo2" if photo and pets else idea.get("mode", "video"))],
                           check=True, capture_output=True, timeout=120)
            for c, cut_pet in pets:
                subprocess.run([PY, "-I", COMPOSE, "add", out, cut_pet, out], check=True, capture_output=True, timeout=120)
                idea["pet_lock"] = (" The dog in the first frame stays EXACTLY the same dog in every moment (" +
                                    (c.get("description") or "same coat, markings and harness") + "); never a different dog, never two dogs.")
            s.think("scena", "Preparo il fotogramma di partenza", f"Ambiente: {scene}\nLa tua testa è ritagliata dal muro della foto "
                    "e messa sopra l'ambiente, con un busto sagomato del colore del vestito scelto: così il video parte con un corpo vero.")
            return out
        except Exception as e:
            s.log(f"Fotogramma di partenza non composto ({e}): uso la foto originale")
            return face

    def render(self, idea, face):
        if idea.get("copy_video"):
            return self.render_copy(idea, face)
        cfg = self.store.cfg
        start = self.dog_frame(idea) if idea.get("dog_star") else self.start_frame(idea, face)
        if not start:
            raise RuntimeError("fotogramma di partenza non composto")
        if not self.store.cfg["enabled"]:
            return None
        self.store.think("render", "Passo a MiniMax H3: genero il video" if cfg.get("engine", "h3") == "h3" else "Passo a LTX: genero il video",
                         f"Foto usata: {os.path.basename(face or start)}{' (composta con la scena)' if start != face else ''}\nDurata: {idea['seconds']} s, {cfg['width']}x{cfg['height']}. "
                         "Libero la GPU e accendo ComfyUI.")
        out = os.path.join(VIDEOS, f"v_{int(time.time())}.mp4")
        clips = [idea["clip1"], idea["clip2"]] + list(idea["extra"])
        if idea.get("dog_star"):
            # parte dal ritratto generato (dog_portrait) e si muove: niente ultimo fotogramma fisso
            said = (' At about 6 seconds the dog looks into the camera and says out loud, in a clear cute cheerful voice: "' +
                    idea["speech"] + '", its mouth moving in sync with the words.') if idea.get("speech") else ""
            text = ("Use the provided start image as the first frame. One single continuous shot, no cuts. No people." + idea.get("pet_lock", "") + said +
                    " No text, captions, signs or written letters anywhere. Timeline:\n[0s-5s] " + idea["clip1"] + "\n[5s-10s] " + idea["clip2"])
            res = self.run_long([PY, "-I", LONG, *(["--engine", "h3"] if cfg.get("engine", "h3") == "h3" else []), "--image", start,
                                 "--seconds", str(idea["seconds"]), "--width", str(cfg["width"]),
                                 "--height", str(cfg["height"]), "--audio", "keep", "--prompt", text, "--out", out], out)
            if res:
                res = self.mux_music(res, idea)
                if idea.get("meme_text"):
                    self.apply_meme_text(res, idea["meme_text"], "top")
            return res
        if cfg.get("engine", "h3") == "h3":
            # MiniMax H3 fa fino a 15 s in un colpo solo: raggruppo le scene da 5 s a blocchi di 3 in un unico copione a tempi
            blocks = []
            for i in range(0, len(clips), 3):
                grp = clips[i:i + 3]
                blocks.append("Timeline (the same person from the start image throughout, consistent face and hair):\n" + "\n".join(
                    f"[{5 * k}s-{5 * (k + 1)}s] {c}" for k, c in enumerate(grp)) + closing(idea) + ID_LOCK + idea.get("pet_lock", ""))
            cmd = [PY, "-I", LONG, "--engine", "h3", "--image", start, "--seconds", str(idea["seconds"]),
                   "--width", str(cfg["width"]), "--height", str(cfg["height"]), "--audio", "keep",
                   "--prompt", "Use the provided start image as the first frame. " + blocks[0],
                   *[a for b in blocks[1:] for a in ("--part", "Continue seamlessly from the previous shot. " + b)], "--out", out]
        else:
            cmd = [PY, "-I", LONG, "--image", start, "--seconds", str(idea["seconds"]),
                   "--width", str(cfg["width"]), "--height", str(cfg["height"]), "--audio", "keep",
                   "--prompt", "Use the provided start image as the first frame. " + idea["clip1"] + closing(idea) + ID_LOCK + idea.get("pet_lock", ""),
                   *[a for c in clips[1:]
                     for a in ("--part", "Continue seamlessly from the previous shot. " + c + closing(idea) + ID_LOCK + idea.get("pet_lock", ""))], "--out", out]
        res = self.run_long(cmd, out)
        if res and start != face:
            # H3 parte dal collage con la faccia ritagliata (piatta) e la trasforma in volto generato dopo ~1-1.5 s
            self.trim_intro(res, 1.5 if cfg.get("engine", "h3") == "h3" else 0.25)
        if res:
            if idea.get("copy_audio"):
                self.use_copy_audio(res, idea)
            else:
                res = self.mux_music(res, idea)
            if idea.get("meme_text"):
                self.apply_meme_text(res, idea["meme_text"], idea.get("meme_position", "top"))
        return res

    def render_copy(self, idea, face):
        """Copia con me: nessun testo, niente canzoni o effetti aggiunti. Se nel video c'e' una persona, H3/LTX
        rigenera il video originale (stesso ballo, movimento, inquadratura, vestiti) col volto dell'utente;
        altrimenti copia il video identico. L'audio resta quello originale del video copiato."""
        src = idea["copy_video"]
        out = os.path.join(VIDEOS, f"v_{int(time.time())}.mp4")
        if idea.get("copy_source_direct"):
            shutil.copyfile(src, out)
            self.store.log("Copia con me: video copiato identico (nessuna persona da sostituire)")
            return out
        cfg = self.store.cfg
        start = self.start_frame(idea, face)
        if not start:
            raise RuntimeError("fotogramma di partenza non composto")
        if not cfg["enabled"]:
            return None
        self.store.think("render", "Copio il video con te protagonista (stesso ballo, stessa scena)",
                         f"Video originale: {os.path.basename(src)}\n"
                         "Rigenero il video seguendo lo stesso ballo e la stessa scena, senza testo e senza aggiunte.")
        h3 = cfg.get("engine", "h3") == "h3"
        prompt = ("Use the provided start image as the first frame. " + idea["copy_prompt"] +
                  " IDENTITY LOCK: the person keeps EXACTLY the same face, skin tone, eyes, nose and curly dark brown hair "
                  "as in the start image, in every moment; the face never changes or becomes someone else.")
        part = "Continue seamlessly from the previous shot. " + prompt
        if h3 and idea["seconds"] > 15.0:
            entries = re.findall(r"At ([0-9.]+)s:\s*([^;]+)", idea.get("copy_action") or "")
            tail = [f"At {t}s: {txt.strip()}" for t, txt in entries if float(t) >= idea["seconds"] / 2 - 0.5]
            if tail:
                head = prompt.split(" Follow this exact")[0]
                part = ("Continue seamlessly from the previous shot. " + head +
                        " Keep the same person, outfit, setting, camera and rhythm; keep dancing from the pose at the start of "
                        "this clip. Later in the video: " + "; ".join(tail) + ".")
        cmd = [PY, "-I", LONG, *(["--engine", "h3"] if h3 else []), "--image", start, "--seconds", str(idea["seconds"]),
               "--width", str(cfg["width"]), "--height", str(cfg["height"]), "--audio", "keep",
               "--prompt", prompt, "--part", part, "--out", out]
        res = self.run_long(cmd, out)
        trim = 2.2 if h3 and start != face else (0.25 if start != face else 0.0)   # 2.2s: H3 finisce di assestare il volto vero dopo il collage
        if res and trim:
            self.trim_intro(res, trim)
        if res:
            res = self.use_copy_audio(res, idea, offset=trim)
        return res

    def use_copy_audio(self, path, idea, offset=0.0):
        """Copia con me: tiene l'AUDIO ORIGINALE del video copiato (stessa canzone/voce), tagliato alla durata del video.
        offset = secondi iniziali tolti al video (intro col fotogramma finto), così audio e ballo restano sincronizzati."""
        src = idea.get("copy_audio") or ""
        if not src or not os.path.exists(src):
            return path
        try:
            dur = self.probe(path)[0]
        except Exception:
            dur = 10.0
        has_audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                                    "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip()
        if not has_audio:
            return path
        tmp = path + ".copyaudio.mp4"
        fade = max(0.2, dur - 0.4)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-ss", f"{max(0.0, offset):.3f}",
                            "-stream_loop", "-1", "-i", src,
                            "-filter_complex", f"[1:a]aresample=48000,afade=t=out:st={fade:.2f}:d=0.4[a]",
                            "-map", "0:v:0", "-map", "[a]", "-t", f"{dur:.2f}", "-c:v", "copy",
                            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp],
                           capture_output=True, text=True, timeout=300)
        if r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 10000:
            os.replace(tmp, path)
            self.store.log(f"Audio originale del video copiato riusato ({os.path.basename(src)})")
        else:
            self.store.log("Audio originale non riusato: " + (r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "ffmpeg"))
            with contextlib.suppress(FileNotFoundError):
                os.remove(tmp)
        return path

    def mux_music(self, path, idea):
        """Aggiunge la canzone VERA sotto l'audio generato, abbassandola quando nel video si sente qualcosa."""
        track, query = idea.get("music_track") or "", idea.get("music_query") or ""
        if not track and not query:
            return path
        s = self.store
        self.set("video", f"Cerco la canzone: {query or track}...", 0)
        try:
            src = music.resolve(track, query)
        except Exception as e:
            s.log(f"Canzone non disponibile ({query or track}): {e}")
            return path
        if not src:
            return path
        idea["music_file"] = os.path.basename(src)
        try:
            dur = self.probe(path)[0]
        except Exception:
            dur = 10.0
        try:
            start = max(0.0, float(idea.get("music_start") or 0))
        except (TypeError, ValueError):
            start = 0.0
        fade = max(0.3, dur - 0.7)
        tmp = path + ".music.mp4"
        fades = f"afade=t=in:st=0:d=0.2,afade=t=out:st={fade:.2f}:d=0.7"
        has_audio = bool(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                                         "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip())
        vol = self._music_volume(src, start, dur)
        if has_audio:
            graph = (f"[0:a]aresample=48000,asplit=2[voce][chiave];"
                     f"[1:a]aresample=48000,volume={vol:.1f}dB,{fades}[m];"
                     "[m][chiave]sidechaincompress=threshold=0.06:ratio=4:attack=25:release=450[sotto];"
                     "[voce][sotto]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.97[a]")
        else:
            graph = f"[1:a]aresample=48000,volume={vol:.1f}dB,{fades},alimiter=limit=0.97[a]"
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", path, "-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", src,
               "-filter_complex", graph, "-map", "0:v:0", "-map", "[a]", "-t", f"{dur:.2f}", "-c:v", "copy",
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 10000:
            os.replace(tmp, path)
            s.log(f"Canzone aggiunta: {idea['music_file']} (da {start:.1f}s)")
        else:
            s.log("Canzone non aggiunta: " + (r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "ffmpeg"))
            with contextlib.suppress(FileNotFoundError):
                os.remove(tmp)
        return path

    @staticmethod
    def _music_volume(src, start, dur, target=-15.0):
        """Guadagno in dB per portare la canzone a un livello confrontabile con la voce generata."""
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", src,
                            "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, timeout=60)
        m = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?) dB", r.stderr)
        return max(-10.0, min(24.0, target - float(m.group(1)))) if m else 0.0

    def _probe_size(self, path):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", path], capture_output=True, text=True, timeout=30)
        w, h = r.stdout.strip().split(",")[:2]
        return int(w), int(h)

    def apply_meme_text(self, path, text, position="top"):
        """Testo meme VERO, scritto nel video/foto con ffmpeg (font grande, bianco, bordo nero), non dall'AI video."""
        text = (text or "").strip()
        if not text:
            return path
        photo = path.lower().endswith(".png")
        try:
            w, h = self._probe_size(path)
        except Exception as e:
            self.store.log(f"Testo meme saltato (dimensioni non lette): {e}")
            return path
        max_chars = max(12, int(w / 27))
        lines = textwrap.wrap(text, max_chars)[:3] or [text[:max_chars]]
        longest = max(len(l) for l in lines)
        font = max(22, min(int(h / 13), int(w * 0.88 / (longest * 0.60))))
        txt, png = path + ".meme.txt", path + ".meme.png"
        with open(txt, "w") as f:
            f.write("\n".join(lines))
        # testo in PNG con PangoCairo: il vecchio drawtext non ha il fallback per le emoji (uscivano quadratini)
        r = subprocess.run(["/usr/bin/python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "textpng.py"),
                            txt, str(font), png], capture_output=True, text=True, timeout=60)
        y = int(h * (0.76 if position == "bottom" else 0.07))
        tmp = path + ".meme" + (".png" if photo else ".mp4")
        if r.returncode != 0 or not os.path.exists(png):
            self.store.log("Testo meme non applicato (emoji): " + (r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "textpng"))
            with contextlib.suppress(FileNotFoundError):
                os.remove(txt)
            return path
        ov = f"[0][1]overlay=(W-w)/2:{y}"
        if photo:
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", path, "-i", png, "-filter_complex", ov, "-frames:v", "1", tmp]
        else:
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", path, "-i", png, "-filter_complex", ov, "-c:v", "libx264", "-crf", "17",
                   "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", tmp]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        for f in (txt, png):
            with contextlib.suppress(FileNotFoundError):
                os.remove(f)
        if r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 10000:
            os.replace(tmp, path)
        else:
            self.store.log("Testo meme non applicato: " + (r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "ffmpeg"))
            with contextlib.suppress(FileNotFoundError):
                os.remove(tmp)
        return path

    def trim_intro(self, path, secs=0.25):
        """Toglie l'inizio con il fotogramma di partenza finto (faccia piatta ritagliata/sagoma): H3 ci mette ~0.8-1 s
        a trasformarlo in un volto vero, quindi in H3 si taglia 1 s; in loop si vedrebbe a ogni giro."""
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

    def is_image(self, path):
        """Controlla se il file è un'immagine (per proposte di montaggio con foto)."""
        mime, _ = mimetypes.guess_type(path)
        return mime is not None and mime.startswith("image/")

    def is_sdxl(self, path):
        """Controlla se il file video è già in risoluzione 1080p (1920x1080)."""
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                               capture_output=True, text=True)
            w, h = r.stdout.strip().split(",")
            return int(w) >= 1800 and int(h) >= 900  # considera 1080p se minimo 1800x900
        except Exception:
            return False

    def edit_proposal(self, prop):
        s = self.store
        try:
            src = prop["source"]
            if self.is_image(src):
                dur, has_audio = 5.0, False   # immagine: durata fittizia per piano, niente audio
            else:
                dur, has_audio = self.probe(src)
            self.set("idea", "Il modello pianifica il montaggio...")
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
        # --- Upscale a 1080p definitivo ---
        if not self.is_sdxl(out):
            ts = int(time.time())
            out_1080p = os.path.join(VIDEOS, f"v_{ts}_1080p.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out,
                            "-vf", "scale=1920:1080:lanczos",
                            "-c:a", "copy", out_1080p], check=True)
            out = out_1080p
        # -----------------------------------
        vid = s.add_video(plan["title"], plan["description"], ["edit"], prop["text"], json.dumps(plan, ensure_ascii=False), out, plan=plan)
        s.finish_proposal(prop["id"], vid)
        s.log(f"Video montato #{vid} pronto: {plan['title']}")
        self.errors = 0

    def render_edit(self, plan, src, has_audio):
        ts = int(time.time())
        out = os.path.join(VIDEOS, f"v_{ts}_edit.mp4")
        tmp = os.path.join(VIDEOS, f"tmp_{ts}")
        os.makedirs(tmp, exist_ok=True)
        try:
            is_img = self.is_image(src)
            if is_img:
                base_dur = max(1.0, plan["trim_end"])
                trimmed = os.path.join(tmp, "base.mp4")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", src,
                                "-t", f"{base_dur:.2f}", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p",
                                "-vf", "scale=576:1024:force_original_aspect_ratio=decrease,pad=576:1024:(ow-iw)/2:(oh-ih)/2",
                                "-c:a", "aac", "-b:a", "128k", trimmed], check=True)
                dur = base_dur
            else:
                dur = max(1.0, plan["trim_end"] - plan["trim_start"])
                self.set("video", "Taglio il video...", 5)
                trimmed = os.path.join(tmp, "trim.mp4")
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
                res = self.run_long(cmd, out)
            else:
                res = self.ffmpeg_edit(plan, trimmed, dur, has_audio, out, tmp)
            if res:
                res = self.mux_music(res, plan)
            return res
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
