"""Modelli presenti sul PC (Ollama e file .gguf per llama.cpp) e chiamata al modello scelto dal pannello."""
import glob, json, os, re, shutil, socket, struct, subprocess, tempfile, time, urllib.error, urllib.request

PREFIX = "llamacpp:"
MAGNITUDE = "magnitude:"
MAGNITUDE_EXE = os.path.expanduser("~/.magnitude/bin/magnitude")
REASONING_ROOM = 10000       # token in piu' per i modelli che ragionano prima di rispondere
SKIP_DIRS = {"blobs", "node_modules", "__pycache__", "$RECYCLE.BIN", "System Volume Information"}
_cache = {"at": 0.0, "key": None, "found": []}


# --- file .gguf -------------------------------------------------------------------------------------------
_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def _read(f, fmt):
    return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]


def _string(f):
    return f.read(_read(f, "<Q")).decode("utf-8", "replace")


def _value(f, kind):
    if kind == 8:
        return _string(f)
    if kind == 9:                                   # elenco: lo salto
        sub, n = _read(f, "<I"), _read(f, "<Q")
        if sub in _SIZES:
            f.seek(_SIZES[sub] * n, 1)
        else:
            for _ in range(n):
                _value(f, sub)
        return None
    return int.from_bytes(f.read(_SIZES[kind]), "little")


def is_llm(path):
    """Vero se il .gguf e' un modello di testo: esclude video, immagini e i proiettori visivi (mmproj)."""
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                return False
            _read(f, "<I")
            _read(f, "<Q")
            arch = ""
            for _ in range(min(_read(f, "<Q"), 200)):
                key = _string(f)
                value = _value(f, _read(f, "<I"))
                if key == "general.architecture":
                    arch = value
                elif arch and key == arch + ".context_length":
                    return arch != "clip"
    except (OSError, struct.error, KeyError):
        return False
    return False


def gguf_dirs(cfg):
    dirs = cfg.get("gguf_dirs") or ["~/models"] + glob.glob("/mnt/*") + glob.glob("/run/media/*/*")
    return [d for d in (os.path.expanduser(str(d)) for d in dirs) if os.path.isdir(d)]


def scan_gguf(cfg, max_depth=4):
    key = tuple(gguf_dirs(cfg))
    if _cache["key"] == key and time.time() - _cache["at"] < 600:
        return _cache["found"]
    found, seen = [], set()          # lo stesso file puo' comparire in piu' cartelle o montaggi: lo mostro una volta
    for root in key:
        for folder, subs, files in os.walk(root):
            depth = 0 if folder == root else os.path.relpath(folder, root).count(os.sep) + 1
            subs[:] = [] if depth >= max_depth else [s for s in subs if s not in SKIP_DIRS and not s.startswith(".")]
            for name in files:
                part = re.search(r"-(\d{5})-of-\d{5}\.gguf$", name)
                if not name.lower().endswith(".gguf") or "mmproj" in name.lower() or (part and int(part.group(1)) != 1):
                    continue
                path = os.path.join(folder, name)
                pieces = (glob.glob(glob.escape(os.path.join(folder, name[:part.start()])) + "-*-of-*.gguf")
                          if part else [path])
                try:
                    size = sum(os.path.getsize(p) for p in pieces)
                except OSError:
                    continue
                if size > 500 * 2**20 and (name.lower(), size) not in seen and is_llm(path):
                    seen.add((name.lower(), size))
                    found.append({"id": PREFIX + path, "name": re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", name),
                                  "backend": "llamacpp", "size_gb": round(size / 2**30, 1), "vision": False})
    found.sort(key=lambda m: m["name"].lower())
    _cache.update(at=time.time(), key=key, found=found)
    return found


# --- elenco -----------------------------------------------------------------------------------------------
def _post(url, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ollama_models(cfg):
    try:
        with urllib.request.urlopen(cfg["ollama_url"] + "/api/tags", timeout=10) as r:
            tags = json.loads(r.read()).get("models", [])
    except (OSError, ValueError):
        return []
    out = []
    for m in tags:
        caps = m.get("capabilities")
        if caps is None:
            try:
                caps = _post(cfg["ollama_url"] + "/api/show", {"model": m["name"]}, 10).get("capabilities", [])
            except (OSError, ValueError):
                caps = ["completion"]
        if "completion" in caps:
            out.append({"id": m["name"], "name": m["name"], "backend": "ollama",
                        "size_gb": round(m.get("size", 0) / 2**30, 1), "vision": "vision" in caps})
    return sorted(out, key=lambda m: m["name"])


def list_models(cfg):
    llamacpp = scan_gguf(cfg) if shutil.which(cfg.get("llama_server") or "llama-server") else []
    return ollama_models(cfg) + llamacpp + magnitude_models(cfg)


def _magnitude_url(cfg):
    return cfg.get("magnitude_url", "http://127.0.0.1:10100") + "/inference/v1"


def magnitude_models(cfg):
    try:
        with urllib.request.urlopen(_magnitude_url(cfg) + "/models", timeout=10) as r:
            data = json.loads(r.read()).get("data", [])
    except (OSError, ValueError):
        return []
    return [{"id": MAGNITUDE + m["id"], "name": m["id"].split("/")[-1].removesuffix(".gguf") + " (Magnitude)",
             "backend": "magnitude", "size_gb": 0, "vision": False} for m in data]


def _magnitude(cfg, model, messages, temperature, num_predict, fmt):
    """Chiede a `magnitude serve` e poi scarica il modello: la VRAM deve tornare libera per il video."""
    try:                                            # ComfyUI acceso tiene ancora i modelli in VRAM
        _free_comfy()
    except OSError:
        pass
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": num_predict,
            "reasoning_effort": "none"}
    if fmt == "json":
        body["response_format"] = {"type": "json_object"}
    elif fmt:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "risposta", "schema": fmt}}
    url = _magnitude_url(cfg) + "/chat/completions"
    try:
        try:
            out = _post(url, body, 1500)
        except urllib.error.HTTPError as e:
            if not _stop_idle_comfy():
                raise RuntimeError(f"Magnitude: {e.read().decode('utf-8', 'replace')[:300]}") from e
            out = _post(url, body, 1500)
        return out["choices"][0]["message"].get("content") or ""
    finally:
        subprocess.run([MAGNITUDE_EXE, "models", "stop", model], capture_output=True, timeout=120)


def _free_comfy():
    req = urllib.request.Request("http://127.0.0.1:8188/free", b'{"unload_models":true,"free_memory":true}',
                                 {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def _stop_idle_comfy():
    """Se ComfyUI e' acceso ma senza lavori in coda lo spengo (long_video.py lo riaccende quando serve)."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=10) as r:
            queue = json.loads(r.read())
    except (OSError, ValueError):
        return False
    if queue.get("queue_running") or queue.get("queue_pending"):
        return False
    subprocess.run(["systemctl", "--user", "stop", "comfyui.service"], capture_output=True, timeout=120)
    time.sleep(3)
    return True


# --- chiamata ---------------------------------------------------------------------------------------------
def chat(cfg, messages, temperature=1.0, num_predict=900, fmt=None):
    if cfg["model"].startswith(MAGNITUDE):
        out = _magnitude(cfg, cfg["model"][len(MAGNITUDE):], messages, temperature, num_predict + 1000, fmt)
    elif cfg["model"].startswith(PREFIX):
        out = _llamacpp(cfg, cfg["model"][len(PREFIX):], messages, temperature, num_predict + REASONING_ROOM, fmt)
    else:
        out = _ollama(cfg, messages, temperature, num_predict, fmt)
    return re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()


def _ollama(cfg, messages, temperature, num_predict, fmt):
    # Muse Glimmer ragiona sempre, anche con think=False: il ragionamento consuma i token della risposta
    muse = cfg["model"].startswith("muse-glimmer")
    num_ctx = 6144
    if muse:
        num_ctx, num_predict = 16384, num_predict + REASONING_ROOM
    body = {"model": cfg["model"], "messages": messages, "stream": False, "think": False,
            "keep_alive": 0,   # scarica il modello dalla VRAM appena finito: serve tutta a LTX
            "options": {"temperature": temperature, "num_ctx": num_ctx, "num_predict": num_predict}}
    if fmt and muse:
        body["format"] = fmt   # senza, Ollama a volte non riesce a leggere la sua risposta (errore 500)
    msg = _post(cfg["ollama_url"] + "/api/chat", body, 1500)["message"]
    if not msg.get("content", "").strip() and msg.get("thinking"):     # ha speso tutto a ragionare: piu' spazio
        body["options"].update(num_ctx=16384, num_predict=num_predict + REASONING_ROOM)
        msg = _post(cfg["ollama_url"] + "/api/chat", body, 1500)["message"]
    return msg.get("content", "")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tail(log):
    log.seek(0)
    lines = log.read().decode("utf-8", "replace").strip().splitlines()
    errors = [l for l in lines if re.search(r"error|failed|unknown|out of memory", l, re.I)]
    return " | ".join((errors or lines)[-3:])[-400:]


def _llamacpp(cfg, path, messages, temperature, num_predict, fmt):
    """Avvia llama-server col file scelto, fa la domanda e lo spegne: la VRAM torna libera per il video."""
    exe = shutil.which(cfg.get("llama_server") or "llama-server")
    if not exe:
        raise RuntimeError("llama-server non trovato")
    if not os.path.isfile(path):
        raise RuntimeError(f"modello non trovato: {path}")
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen([exe, "-m", path, "--host", "127.0.0.1", "--port", str(port), "-c", "16384",
                                 "-np", "1", "--jinja", "--no-webui"], stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.time() + 900
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(f"llama.cpp non riesce a caricare {os.path.basename(path)}: {_tail(log)}")
                try:
                    with urllib.request.urlopen(url + "/health", timeout=5):
                        break
                except OSError:
                    if time.time() > deadline:
                        raise RuntimeError("llama.cpp: caricamento troppo lungo")
                    time.sleep(1)
            body = {"messages": messages, "temperature": temperature, "max_tokens": num_predict,
                    "chat_template_kwargs": {"enable_thinking": False}}
            if fmt == "json":
                body["response_format"] = {"type": "json_object"}
            elif fmt:
                body["response_format"] = {"type": "json_schema", "json_schema": {"name": "risposta", "schema": fmt}}
            return _post(url + "/v1/chat/completions", body, 1500)["choices"][0]["message"].get("content") or ""
        finally:
            proc.terminate()
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
