"""Filtro nudità: guarda alcuni fotogrammi di un video (o una foto) con un modello visivo locale (Ollama).
Uso da riga di comando:  python nsfw.py FILE [FILE...]   ->  stampa una riga JSON per file.
Dal codice:  check(path, cfg) -> {"level": "none"|"suggestive"|"explicit", "reason": "..."}"""
import base64, json, os, re, subprocess, sys, tempfile, time, urllib.request

MODEL = "qwen3-vl:30b-a3b"
ASK = ("You are a strict content-safety classifier. Look at these frames from one video. Is there any nudity or sexual "
       "content? Check carefully: bare breasts or chest shaped like breasts on a woman or on a man, bare buttocks, genitals "
       "(also drawn, sculpted or made of food/objects), sexual acts or poses, underwear-only or see-through clothing, "
       "and body shapes that look like genitals. A shirtless man with a normal flat chest is 'none'. "
       'Answer ONLY with JSON: {"level": "none" | "suggestive" | "explicit", "reason": "one short English sentence"}')


def frames(path, n=3, width=320):
    """n fotogrammi (JPEG) distribuiti nel video; per una foto, l'immagine stessa."""
    if path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        tmp = tempfile.mkdtemp()
        out = os.path.join(tmp, "f1.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vf", f"scale={width}:-2", out], check=True)
        return [out]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                               capture_output=True, text=True).stdout.strip() or 0)
    tmp = tempfile.mkdtemp()
    outs = []
    for i in range(n):
        t = max(0.0, dur * (i + 0.5) / n)
        o = os.path.join(tmp, f"f{i}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
                        f"scale={width}:-2", o], check=True)
        outs.append(o)
    return outs


def check(path, cfg=None):
    url = (cfg or {}).get("ollama_url", "http://127.0.0.1:11434")
    fr = frames(path)
    imgs = [base64.b64encode(open(f, "rb").read()).decode() for f in fr]
    body = {"model": MODEL, "stream": False, "think": False, "keep_alive": os.environ.get("NSFW_KEEP", 0),
            "messages": [{"role": "user", "content": ASK, "images": imgs}],
            # Ollama da solo mette tutti i livelli sulla GPU da 12 GB e va in "CUDA out of memory" (errore 500): ne metto meno
            "options": {"temperature": 0.0, "num_predict": 120, "num_ctx": 4096,
                        "num_gpu": int((cfg or {}).get("vision_gpu_layers", 18))}}
    req = urllib.request.Request(url + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    txt = ""
    for attempt in range(6):                    # a volte Ollama risponde 500 mentre carica il modello: riprovo
        try:
            with urllib.request.urlopen(req, timeout=1200) as r:
                txt = json.loads(r.read())["message"]["content"]
            if txt.strip():
                break
        except Exception:
            if attempt == 5:
                raise
        time.sleep(8)
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        d = json.loads(m.group(0))
        lvl = str(d.get("level", "none")).lower()
        return {"level": lvl if lvl in ("none", "suggestive", "explicit") else "none", "reason": str(d.get("reason", ""))[:200]}
    except Exception:
        return {"level": "unknown", "reason": txt[:200]}


def prepare():
    """Libera la scheda video da ComfyUI (che tiene i modelli in memoria dopo un lavoro) e aspetta che si svuoti."""
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8188/free", b'{"unload_models":true,"free_memory":true}',
                                                      {"Content-Type": "application/json"}), timeout=10).read()
    except Exception:
        pass
    for _ in range(40):
        try:
            used = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                      capture_output=True, text=True).stdout.split()[0])
        except Exception:
            return
        if used < 4000:
            return
        time.sleep(3)


if __name__ == "__main__":
    prepare()
    for p in sys.argv[1:]:
        try:
            print(json.dumps({"file": p, **check(p)}, ensure_ascii=False), flush=True)
        except Exception as e:
            print(json.dumps({"file": p, "level": "error", "reason": str(e)[:200]}), flush=True)
