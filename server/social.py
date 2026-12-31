"""Accessi e pubblicazione su TikTok / YouTube / Instagram con un browser virtuale. Porta 8789, servizio a parte.

- L'accesso lo fa l'utente, a mano, dentro la finestra di Chrome mostrata in /accessi. Qui non si leggono,
  non si salvano e non si scrivono nei log password o codici: resta solo la sessione nel profilo di Chrome.
- CAPTCHA, verifiche e pagine cambiate non si aggirano: il lavoro passa in stato "help" e finisce l'utente.
- Si entra solo dal PC stesso o da Tailscale (cifrato): dalla Wi-Fi le password viaggerebbero in chiaro.
Avvio: ./run-social.sh   (SOCIAL_DRY_RUN=1: compila tutto ma non preme «Pubblica»)
"""
import asyncio, base64, contextlib, hmac, ipaddress, json, os, re, shutil, socket, sqlite3, subprocess, time
import urllib.parse, urllib.request
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright

from tube_api import router as tube_router

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
PROFILE = os.environ.get("SOCIAL_PROFILE") or os.path.join(DATA, "browser")    # sessioni: leggibili solo dall'utente
JOBS_DB = os.environ.get("SOCIAL_DB") or os.path.join(DATA, "social.db")
STUDIO = "http://127.0.0.1:8787"                   # server principale (HD e video fatti dalle foto)
PORTS = (8787, 8789)
W, H = 1280, 900
IDLE = 10 * 60                                     # il browser si chiude dopo 10 minuti senza lavori né spettatori
HELP = 20 * 60                                     # tempo per finire a mano una pubblicazione
HD_WAIT = 20 * 60
CHECKS = 20 * 60                                   # controlli di YouTube prima di pubblicare
DRY_RUN = bool(os.environ.get("SOCIAL_DRY_RUN"))
HANDOFF = "Continua tu nella finestra e premi il tasto per pubblicare."

SITES = {
    "tiktok": {"name": "TikTok", "login": "https://www.tiktok.com/login", "domain": "tiktok.com", "cookies": ("sessionid",)},
    "youtube": {"name": "YouTube", "login": "https://studio.youtube.com/", "domain": "youtube.com", "cookies": ("LOGIN_INFO", "SAPISID")},
    "instagram": {"name": "Instagram", "login": "https://www.instagram.com/accounts/login/", "domain": "instagram.com", "cookies": ("sessionid",)},
}


class NeedHelp(Exception):
    """Il browser è fermo su qualcosa che deve fare l'utente (verifica, avviso, tasto non trovato)."""


# --- dati -----------------------------------------------------------------------------------------------
def studio_row(sql, args=()):
    db = sqlite3.connect(f"file:{os.path.join(DATA, 'studio.db')}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    with contextlib.closing(db):
        return db.execute(sql, args).fetchone()


def token():
    return json.loads(studio_row("SELECT v FROM kv WHERE k='config'")["v"])["token"]


class Jobs:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, updated REAL,
            vid INTEGER, platform TEXT, title TEXT, text TEXT, hd INTEGER, kids INTEGER, state TEXT, detail TEXT, url TEXT)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS logins(platform TEXT PRIMARY KEY, ok INTEGER, checked REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS copies(id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, src TEXT, state TEXT, detail TEXT)")
        self.db.execute("UPDATE copies SET state='wait' WHERE state='look'")      # riavvio mentre guardava il video: ricomincia
        self.db.execute("CREATE TABLE IF NOT EXISTS prefs(k TEXT PRIMARY KEY, v TEXT)")
        # riavvio a metà: potrebbe essere già uscito, quindi non si riprova da soli
        self.db.execute("UPDATE jobs SET state='error', detail=? WHERE state IN('uploading','help')",
                        ("Interrotto a metà: controlla sul profilo se è uscito prima di riprovare.",))
        self.db.execute("UPDATE jobs SET state='queued', detail='In coda' WHERE state='hd'")
        self.db.commit()

    def rows(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args)]

    def get(self, jid):
        return next(iter(self.rows("SELECT * FROM jobs WHERE id=?", (jid,))), None)

    def add(self, **k):
        now = time.time()
        k = {**k, "created": now, "updated": now, "state": "queued", "detail": "In coda", "url": ""}
        cur = self.db.execute(f"INSERT INTO jobs({','.join(k)}) VALUES({','.join('?' * len(k))})", tuple(k.values()))
        self.db.commit()
        return cur.lastrowid

    def set(self, jid, **k):
        k["updated"] = time.time()
        self.db.execute(f"UPDATE jobs SET {','.join(c + '=?' for c in k)} WHERE id=?", (*k.values(), jid))
        self.db.commit()

    def set_login(self, platform, ok):
        self.db.execute("INSERT INTO logins VALUES(?,?,?) ON CONFLICT(platform) DO UPDATE SET ok=excluded.ok, checked=excluded.checked",
                        (platform, int(ok), time.time()))
        self.db.commit()

    def prefs(self):
        """Impostazioni del tasto Condividi e di SwipeTube, uguali per telefono e web."""
        p = {"targets": [], "hd": True, "kids": False, "tube_night": True, "tube_hour": "01:00"}
        p.update({r["k"]: json.loads(r["v"]) for r in self.db.execute("SELECT * FROM prefs")})
        return p

    def set_prefs(self, p):
        for k, v in p.items():
            self.db.execute("INSERT INTO prefs VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
        self.db.commit()

    def logins(self):
        return {r["platform"]: bool(r["ok"]) for r in self.db.execute("SELECT * FROM logins")}


# --- audio del browser virtuale -------------------------------------------------------------------------------
SINK, RATE = "swipereel", 32000


def pactl(*args):
    return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=10, check=True).stdout.strip()


def audio_sink():
    """Uscita audio finta solo per il browser virtuale: le casse del PC restano libere."""
    if re.search(rf"\t{SINK}\t", pactl("list", "short", "sinks")):
        return
    before = pactl("get-default-sink")
    pactl("load-module", "module-null-sink", f"sink_name={SINK}",
          "sink_properties=device.description=SwipeReel priority.session=1 priority.driver=1")
    for _ in range(8):                                  # il desktop sceglie da solo ogni uscita nuova: rimetto quella di prima
        time.sleep(0.25)
        if before != SINK and pactl("get-default-sink") == SINK:
            pactl("set-default-sink", before)


class Audio:
    """Un solo parec per tutti gli ascoltatori: 16 bit stereo, circa 1 Mbit/s."""

    def __init__(self):
        self.listeners, self.task = set(), None

    def add(self, ws):
        q = asyncio.Queue(25)                           # un secondo: se la rete resta indietro si salta, non si accumula ritardo
        self.listeners.add(q)
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self._run())
        return q

    async def _run(self):
        await asyncio.to_thread(audio_sink)
        p = await asyncio.create_subprocess_exec("parec", "-d", f"{SINK}.monitor", "--format=s16le", f"--rate={RATE}", "--channels=2",
                                                 "--latency-msec=40", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            while self.listeners:
                data = await p.stdout.readexactly(RATE * 4 // 25)
                for q in self.listeners:
                    if q.full():
                        q.get_nowait()
                    q.put_nowait(data)
        except asyncio.IncompleteReadError:
            pass
        finally:
            with contextlib.suppress(ProcessLookupError):
                p.terminate()
            await p.wait()


audio = Audio()


# --- browser virtuale -------------------------------------------------------------------------------------
class Browser:
    """Chrome normale su uno schermo virtuale (Xvfb): non compare sul desktop e non usa la scheda video."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.xvfb = self.chrome = self.pw = self.browser = self.ctx = self.page = self.cdp = None
        self.viewers = set()
        self.frame = None
        self.size = (W, H)
        self.last = time.time()
        self.sound = False

    @property
    def alive(self):
        return bool(self.browser and self.browser.is_connected() and self.chrome and self.chrome.poll() is None)

    async def start(self, sound=None):
        """sound=True: l'audio va nell'uscita virtuale, da cui /audio lo manda a chi guarda; None = va bene com'è."""
        async with self.lock:
            self.last = time.time()
            if self.alive and sound in (None, self.sound):
                return
            self.sound = bool(sound)
            await self._stop()
            os.makedirs(PROFILE, mode=0o700, exist_ok=True)
            os.chmod(PROFILE, 0o700)
            r, w = os.pipe()
            self.xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", f"{W}x{H}x24", "-nolisten", "tcp"],
                                         pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.close(w)
            with os.fdopen(r) as f:
                display = (await asyncio.to_thread(f.readline)).strip()
            if not display:
                await self._stop()
                raise RuntimeError("schermo virtuale non avviato")
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            exe = shutil.which("google-chrome-stable") or shutil.which("google-chrome") or shutil.which("chromium")
            if not exe:
                await self._stop()
                raise RuntimeError("Google Chrome non è installato")
            env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"}
            if self.sound:
                await asyncio.to_thread(audio_sink)
                env["PULSE_SINK"] = SINK
            self.chrome = subprocess.Popen(
                [exe, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={port}", "--ozone-platform=x11", "--no-first-run",
                 "--no-default-browser-check", "--password-store=basic", "--disable-gpu", "--lang=it", *(["--autoplay-policy=no-user-gesture-required"] if self.sound else ["--mute-audio"]),
                 "--hide-crash-restore-bubble", "--window-position=0,0", f"--window-size={W},{H}", "about:blank"],
                env={**env, "DISPLAY": f":{display}", "LANGUAGE": "it"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.pw = await async_playwright().start()
            for _ in range(60):
                try:
                    self.browser = await self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                    break
                except PlaywrightError:
                    if self.chrome.poll() is not None:
                        break
                    await asyncio.sleep(0.5)
            if not self.browser:
                await self._stop()
                raise RuntimeError("Chrome non si è avviato")
            self.ctx = self.browser.contexts[0]
            self.ctx.set_default_timeout(30000)
            self.ctx.on("page", lambda p: asyncio.create_task(self.focus(p)))     # finestre popup (es. «Accedi con Google»)
            await self.focus(self.ctx.pages[0] if self.ctx.pages else await self.ctx.new_page())

    async def focus(self, page):
        """Mostra questa pagina agli spettatori; quando un popup si chiude torna a quella di prima."""
        if page is self.page and self.cdp:
            return
        try:
            self.page, old = page, self.cdp
            page.once("close", lambda _: asyncio.create_task(self._back(page)))
            if old:
                with contextlib.suppress(Exception):
                    await old.detach()
            self.cdp = cdp = await self.ctx.new_cdp_session(page)
            cdp.on("Page.screencastFrame", lambda e: asyncio.create_task(self._frame(cdp, e)))
            if self.viewers:
                await self._cast()
        except PlaywrightError:
            pass

    async def _back(self, closed):
        if self.page is closed and self.alive:
            with contextlib.suppress(PlaywrightError):
                left = [p for p in self.ctx.pages if not p.is_closed()]
                await self.focus(left[-1] if left else await self.ctx.new_page())

    async def _cast(self):
        await self.page.bring_to_front()
        try:
            await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 65, "maxWidth": W, "maxHeight": max(H, 1200)})
        except PlaywrightError as e:
            if "already active" not in str(e):           # la sta già guardando qualcun altro: va bene così
                raise

    async def _frame(self, cdp, e):
        if cdp is self.cdp:
            m = e["metadata"]
            self.size = (m["deviceWidth"], m["deviceHeight"])
            self.frame = base64.b64decode(e["data"])
            for ws in list(self.viewers):
                try:
                    await asyncio.wait_for(ws.send_bytes(self.frame), 5)
                except Exception:
                    self.viewers.discard(ws)
        with contextlib.suppress(Exception):          # dopo l'invio: con una rete lenta Chrome rallenta anche lui
            await cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})

    async def watch(self, ws):
        await self.start()
        if self.frame:
            await ws.send_bytes(self.frame)
        self.viewers.add(ws)
        await self._cast()

    async def unwatch(self, ws):
        self.viewers.discard(ws)
        self.last = time.time()
        if self.alive:
            with contextlib.suppress(Exception):
                await self.remember()
                if not self.viewers:
                    await self.cdp.send("Page.stopScreencast")
                    self.frame = None

    async def input(self, m):
        """Mouse e tastiera dell'utente. Quello che scrive va solo a Chrome: mai nei log."""
        self.last = time.time()
        page, kind = self.page, m.get("k")
        x, y = float(m.get("x", 0)) * self.size[0], float(m.get("y", 0)) * self.size[1]
        if kind == "move":
            await page.mouse.move(x, y)
        elif kind == "down":
            await page.mouse.move(x, y)
            await page.mouse.down()
        elif kind == "up":
            await page.mouse.move(x, y)
            await page.mouse.up()
        elif kind == "wheel":
            await page.mouse.move(x, y)
            await page.mouse.wheel(0, max(-900, min(900, float(m.get("dy", 0)))))
        elif kind == "text":
            await page.keyboard.insert_text(str(m.get("t", ""))[:2000])
        elif kind == "key" and m.get("t") in ("Enter", "Backspace", "Delete", "Tab", "Escape", "ArrowLeft", "ArrowRight",
                                              "ArrowUp", "ArrowDown", "Home", "End", "Control+a"):
            await page.keyboard.press(m["t"])
        elif kind == "back":
            await page.go_back(wait_until="commit")
        elif kind == "reload":
            await page.reload(wait_until="commit")

    async def logged(self, platform):
        s, now = SITES[platform], time.time()
        for c in await self.ctx.cookies():
            d = c["domain"].lstrip(".")
            if (d == s["domain"] or d.endswith("." + s["domain"])) and c["name"] in s["cookies"] and c["value"] \
                    and (c["expires"] < 0 or c["expires"] > now):
                return True
        return False

    async def remember(self):
        """Segna a quali siti si è collegati, così si sa anche a browser chiuso."""
        for p in SITES:
            jobs.set_login(p, await self.logged(p))

    async def _stop(self):
        if self.browser:
            with contextlib.suppress(Exception):          # chiusura pulita: Chrome salva la sessione sul disco
                s = await self.browser.new_browser_cdp_session()
                await asyncio.wait_for(s.send("Browser.close"), 5)
        if self.chrome:
            try:
                await asyncio.to_thread(self.chrome.wait, 10)
            except subprocess.TimeoutExpired:
                self.chrome.terminate()
        if self.pw:
            with contextlib.suppress(Exception):
                await self.pw.stop()
        if self.xvfb:
            self.xvfb.terminate()
            await asyncio.to_thread(self.xvfb.wait)
        self.xvfb = self.chrome = self.pw = self.browser = self.ctx = self.page = self.cdp = self.frame = None

    async def stop(self):
        async with self.lock:
            await self._stop()


# --- passi comuni ------------------------------------------------------------------------------------------
async def first(page, selectors, timeout=8):
    """Il primo elemento visibile fra più alternative (i siti cambiano spesso nomi e lingua), oppure None."""
    end = time.time() + timeout
    while True:
        for s in selectors:
            loc = page.locator(s)
            with contextlib.suppress(PlaywrightError):
                for i in range(min(await loc.count(), 6)):
                    if await loc.nth(i).is_visible():
                        return loc.nth(i)
        if page.is_closed() or time.time() >= end:
            return None
        await asyncio.sleep(0.4)


def named(*words):
    """Pulsanti che si chiamano esattamente così (il testo può stare in un elemento interno)."""
    return [f"role=button[name=/^\\s*({'|'.join(words)})\\s*$/i]"]


async def press(page, selectors, what, timeout=20):
    b = await first(page, selectors, timeout)
    if not b:
        raise NeedHelp(f"Non trovo «{what}». {HANDOFF}")
    await b.click()


async def attach(page, path, timeout=45, where="input[type=file]"):
    """Sceglie il file come farebbe la finestra «Apri»."""
    inp = page.locator(where).first
    try:
        await inp.wait_for(state="attached", timeout=timeout * 1000)
    except PlaywrightError:
        raise NeedHelp("La pagina di caricamento non si è aperta: guarda se il sito chiede una verifica.")
    await inp.evaluate("e=>e.setAttribute('data-sr-file','1')")
    s = await page.context.new_cdp_session(page)      # percorso diretto: nessun limite di dimensione
    r = await s.send("Runtime.evaluate", {"expression": "document.querySelector('[data-sr-file]')"})
    await s.send("DOM.setFileInputFiles", {"files": [path], "objectId": r["result"]["objectId"]})
    await s.detach()


async def fill(page, box, text):
    want = re.sub(r"\s+", "", text)
    for _ in range(3):                                  # a volte il sito rimette il suo testo mentre si scrive
        await box.click()
        await page.keyboard.press("Control+a")
        await page.keyboard.press("Backspace")
        await page.keyboard.insert_text(text)
        await asyncio.sleep(1.5)
        if want in re.sub(r"\s+", "", await box.inner_text()):
            return
    raise NeedHelp("Il testo non si è scritto bene: correggilo tu, poi premi il tasto per pubblicare.")


async def until(check, seconds, step=1.5):
    end = time.time() + seconds
    while time.time() < end:
        with contextlib.suppress(PlaywrightError):
            r = await check()
            if r:
                return r
        await asyncio.sleep(step)
    return None


# --- i tre siti: fill() compila tutto e restituisce il pulsante «Pubblica»; done() riconosce la conferma -----
class YouTube:
    upload = "https://www.youtube.com/upload"
    as_video = True                                     # Shorts non accetta immagini

    @staticmethod
    async def fill(page, job, path, say):
        await attach(page, path)
        title = await first(page, ["#title-textarea #textbox"], 90)
        if not title:
            raise NeedHelp("YouTube non mostra i dettagli del video: guarda se chiede di creare il canale o una verifica.")
        await fill(page, title, re.sub(r"[<>]", "", job["title"])[:100])
        await fill(page, page.locator("#description-textarea #textbox").first, re.sub(r"[<>]", "", job["text"])[:4900])
        kids = "VIDEO_MADE_FOR_KIDS_MFK" if job["kids"] else "VIDEO_MADE_FOR_KIDS_NOT_MFK"
        await press(page, [f"tp-yt-paper-radio-button[name={kids}]"], "Video creato per bambini")
        more = await first(page, ["ytcp-video-metadata-editor #toggle-button"], 5)
        if more:
            await more.click()
        ai = await first(page, ["tp-yt-paper-radio-button[name=VIDEO_HAS_ALTERED_CONTENT_YES]"], 6)
        if not ai:
            raise NeedHelp("Non trovo «Contenuti alterati o sintetici»: segna «Sì», poi vai avanti e pubblica.")
        await ai.click()
        await YouTube.go_public(page)
        say("YouTube riceve il video…")

        async def uploaded():
            t = await page.locator("ytcp-video-upload-progress").first.inner_text()
            return t.strip() and not re.search(r"(caricamento|uploading).*\d+\s*%", t, re.I | re.S)
        if not await until(uploaded, 900):
            raise NeedHelp(f"Il caricamento su YouTube è fermo. {HANDOFF}")
        say("YouTube controlla il video: aspetto che finisca…")
        await YouTube.checked(page)
        return ["#done-button"]

    @staticmethod
    async def go_public(page):
        """Avanti fino a «Visibilità», poi Pubblico."""
        public = None
        for _ in range(5):
            public = await first(page, ["tp-yt-paper-radio-button[name=PUBLIC]"], 2)
            if public:
                break
            await press(page, ["#next-button"], "Avanti")
        if not public:
            raise NeedHelp(f"Non trovo la visibilità «Pubblico». {HANDOFF}")
        await public.click()
        await asyncio.sleep(0.5)
        if await public.get_attribute("aria-checked") != "true":
            raise NeedHelp("La visibilità non è su «Pubblico»: impostala tu e pubblica.")

    @staticmethod
    async def checked(page):
        """Aspetta i controlli di YouTube (di solito pochi minuti): pubblicare prima rischia limitazioni o la rimozione."""
        async def over():
            t = await page.locator("ytcp-video-upload-progress").first.inner_text()
            return t if re.search(r"(controlli completati|checks complete)", t, re.I) else None
        t = await until(over, CHECKS, 3)
        if not t:
            raise NeedHelp("YouTube sta ancora controllando il video dopo 20 minuti: riprova a pubblicarlo tu più tardi.")
        if not re.search(r"(nessun problema|no issues)", t, re.I):
            raise NeedHelp("YouTube ha trovato un problema nel video: leggilo nella finestra e decidi tu se pubblicarlo.")

    @staticmethod
    async def done(page, job):
        # la conferma si riconosce dal testo: l'elemento che la contiene risulta grande zero, quindi «invisibile»
        shared, wait = ["text=/^\\s*(Condividi un link|Share a link)\\s*$/i"], 0
        if job.get("state") != "help":                  # se sta finendo l'utente, non si preme niente al posto suo
            early = page.locator("ytcp-dialog").filter(has_text=re.compile("ancora controllando|still checking", re.I)).locator("#primary-action-button")
            if await early.count() and await early.first.is_visible():
                await early.first.click()               # «OK» = non ancora; mai «Pubblica comunque»
                await YouTube.checked(page)
                await press(page, ["#done-button"], "Pubblica")
                wait = 60
        if not await first(page, shared, wait):
            return None
        box = page.locator("tp-yt-paper-dialog, ytcp-dialog, [role=dialog]").filter(has_text=re.compile("Condividi un link|Share a link", re.I)).last
        url = re.search(r"https://(?:www\.)?(?:youtube\.com/shorts/|youtu\.be/|youtube\.com/watch\?v=)[\w-]+",
                        re.sub(r"\s+", "", await box.inner_text()) if await box.count() else "")
        return url[0] if url else "ok"


class YouTubePost:
    """Le foto su YouTube: un Post del canale (non un video)."""
    upload = "https://studio.youtube.com/"
    as_video = False
    dialog = "ytd-backstage-post-dialog-renderer"
    submit = [f"{dialog} #submit-button button", "#submit-button button"]

    @staticmethod
    async def compose(page):
        """Studio rimanda alla pagina del canale: da lì prendo l'id e apro «Crea post»."""
        async def channel():
            return re.search(r"/channel/(UC[\w-]+)", page.url)
        m = await until(channel, 40, 1)
        if not m:
            raise NeedHelp("YouTube non mostra il tuo canale: guarda se chiede di crearlo o una verifica.")
        await page.goto(f"https://www.youtube.com/channel/{m[1]}/posts?show_create_dialog=1", wait_until="domcontentloaded", timeout=60000)

    @staticmethod
    async def fill(page, job, path, say):
        await YouTubePost.compose(page)
        me = YouTubePost
        box = await first(page, [f"{me.dialog} #contenteditable-root", "#contenteditable-root"], 25)
        if not box:
            opener = await first(page, ["#commentbox-placeholder", "ytd-backstage-post-dialog-renderer #placeholder-area"], 3)
            if opener:
                await opener.click()
                box = await first(page, ["#contenteditable-root"], 8)
        if not box:
            raise NeedHelp("YouTube non apre «Crea post»: forse sul tuo canale i Post non sono ancora attivi.")
        await fill(page, box, job["text"][:4900])
        # il campo del file c'è già ma nascosto: finché non si preme «Immagine» YouTube ignora la foto
        drop = f"{me.dialog} #dropzone"
        await press(page, [f"{me.dialog} #image-button button"], "Immagine")
        if not await first(page, [drop], 10):
            raise NeedHelp(f"YouTube non apre il riquadro della foto: aggiungila tu. {HANDOFF}")
        await attach(page, path, 20, f"{drop} input[type=file]")
        say("YouTube riceve la foto…")

        async def ready():
            pics = await page.locator(f"{me.dialog} img").evaluate_all(
                "l=>l.filter(i=>/^(blob:|data:image)/.test(i.src)&&i.naturalWidth>200&&i.getBoundingClientRect().width>60).length")
            b = await first(page, me.submit, 0)
            return pics and b and await b.is_enabled()
        if not await until(ready, 90):
            raise NeedHelp(f"Non vedo la foto nel Post: aggiungila tu. {HANDOFF}")
        await asyncio.sleep(2)
        return me.submit

    @staticmethod
    async def done(page, job):
        if await first(page, YouTubePost.submit, 0):
            return None                                 # la finestra «Crea post» è ancora aperta
        want = re.sub(r"\s+", "", job["text"])[:40]
        for post in (await page.locator("ytd-backstage-post-thread-renderer").all())[:4]:
            if want in re.sub(r"\s+", "", await post.inner_text()):
                photo = post.locator("ytd-backstage-image-renderer img, ytd-post-multi-image-renderer img")
                if not await photo.count():
                    raise RuntimeError("Il Post è uscito senza la foto: cancellalo e riprova.")
                link = post.locator("a[href*='/post/']").first
                return "https://www.youtube.com" + await link.get_attribute("href") if await link.count() else "ok"
        return None


class TikTok:
    upload = "https://www.tiktok.com/tiktokstudio/upload?lang=it-IT"
    as_video = True

    @staticmethod
    async def fill(page, job, path, say):
        await attach(page, path)
        box = await first(page, [".public-DraftEditor-content", "[data-e2e=caption_container] [contenteditable=true]", "[contenteditable=true]"], 90)
        if not box:
            raise NeedHelp("TikTok non mostra i dettagli del video: guarda se chiede una verifica.")
        for _ in range(5):                              # avvisi e guide che coprono la pagina
            tip = await first(page, ["[class*=joyride] button:has-text('Ok')", *named("Ho capito", "Got it", "Non ora", "Not now", "Ok")], 2)
            if not tip:
                break
            await tip.click()
        await fill(page, box, " ".join(job["text"].split())[:2000] + " ")       # lo spazio chiude i suggerimenti degli hashtag
        who = await first(page, ["[data-e2e=video_visibility_container] [role=combobox]", "[data-e2e=video_visibility_container] button",
                                 ".view-auth-container button"], 5)
        if who and not re.search(r"tutti|everyone", await who.inner_text(), re.I):
            await who.click()
            everyone = await first(page, ["role=option[name=/^\\s*(Tutti|Everyone)/i]"], 5)
            if not everyone:
                raise NeedHelp("TikTok non permette «Tutti» su questo account: scegli tu chi può vederlo e pubblica.")
            await everyone.click()
        elif not who and not await first(page, ["text=/^\\s*(Tutti|Everyone)\\s*$/i"], 2):
            raise NeedHelp("Non riesco a vedere chi può guardare il video: controlla che sia «Tutti» e pubblica.")
        more = await first(page, [".more-btn", "text=/^\\s*(Mostra altro|Mostra di più|Show more)\\s*$/i"], 3)
        if more:
            await more.click()
        # si preme il disegno dell'interruttore: la casella vera è nascosta sotto
        switch = await first(page, ["[data-e2e=aigc_container] .Switch__content", "[data-e2e=aigc_container] [role=switch]"], 6)
        on = "e=>[e.getAttribute('aria-checked'),e.dataset.state].some(v=>v==='true'||v==='checked')"
        if switch and not await switch.evaluate(on):
            await switch.click()
            ok = await first(page, named("Attiva", "Turn on"), 2)
            if ok:
                await ok.click()
            await asyncio.sleep(0.5)
            if not await switch.evaluate(on):
                raise NeedHelp("Non riesco ad attivare «Contenuti generati dall’IA»: attivalo tu e pubblica.")
        say("TikTok riceve il video…")
        post = "[data-e2e=post_video_button]"

        async def ready():
            b = page.locator(post).first
            return await b.is_enabled(timeout=3000) and "true" not in (await b.get_attribute("aria-disabled"), await b.get_attribute("data-disabled"))
        if not await until(ready, 900):
            raise NeedHelp(f"Il caricamento su TikTok è fermo. {HANDOFF}")
        return [post]

    @staticmethod
    async def done(page, job):
        now = await first(page, named("Pubblica ora", "Post now"), 0)       # «controllo non finito: pubblicare lo stesso?»
        if now:
            await now.click()
        ok = "/tiktokstudio/content" in page.url or await first(
            page, ["text=/(video (è stato )?pubblicato|video published|your video has been uploaded)/i"], 0)
        return "ok" if ok else None


class Instagram:
    upload = "https://www.instagram.com/"
    as_video = False                                    # accetta anche le foto

    @staticmethod
    async def fill(page, job, path, say):
        tip = await first(page, named("Non ora", "Not now"), 4)
        if tip:
            await tip.click()
        await press(page, [f"svg[aria-label='{n}']" for n in ("Nuovo post", "New post", "Crea", "Create")], "Crea")
        file_input = page.locator("[role=dialog] input[type=file]")
        if not await until(file_input.count, 4, 0.5):
            post = await first(page, ["a:has(svg[aria-label=Post])", "span:text-is('Post')"], 5)
            if post:
                await post.click()
        await attach(page, path)
        ok = await first(page, named("OK"), 8)            # «i post video ora vengono condivisi come reel»
        if ok:
            await ok.click()
        crop = await first(page, ["svg[aria-label='Seleziona ritaglio']", "svg[aria-label='Select crop']", "svg[aria-label*='ritaglio']"], 25)
        if not crop:
            raise NeedHelp("Instagram non ha accettato il file o chiede una verifica: guarda la finestra.")
        await crop.click()
        ratio = await first(page, ["span:text-is('9:16')", "span:text-is('Originale')", "span:text-is('Original')"], 4)
        if ratio:
            await ratio.click()
        caption = ["[role=dialog] [contenteditable=true][role=textbox]", "[role=dialog] [contenteditable=true]"]
        for _ in range(3):
            if await first(page, caption, 1.5):
                break
            await press(page, named("Avanti", "Next"), "Avanti")
        box = await first(page, caption, 10)
        if not box:
            raise NeedHelp(f"Non trovo il riquadro del testo. {HANDOFF}")
        await fill(page, box, job["text"][:2100])
        ai = await first(page, ["role=switch[name=/\\b(IA|AI)\\b/i]", "role=checkbox[name=/\\b(IA|AI)\\b/i]"], 3)
        if ai and not await ai.is_checked():             # se sul sito non c'è, resta l'avviso #AI nel testo
            await ai.click()
        return named("Condividi", "Share")

    @staticmethod
    async def done(page, job):
        return "ok" if await first(page, ["text=/(reel|post) (è stato|has been) (condiviso|shared)/i"], 0) else None


FLOWS = {"youtube": YouTube, "tiktok": TikTok, "instagram": Instagram}


def flow_for(job):
    v = studio_row("SELECT kind FROM videos WHERE id=?", (job["vid"],))
    return YouTubePost if job["platform"] == "youtube" and v and v["kind"] == "photo" else FLOWS[job["platform"]]


# --- coda di pubblicazione -------------------------------------------------------------------------------------
br = Browser()
jobs: Jobs = None
wake: asyncio.Event = None


def studio_api(path, post=False):
    req = urllib.request.Request(STUDIO + path, data=b"{}" if post else None, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


async def wait_hd(job):
    s = await asyncio.to_thread(studio_api, f"/api/hd/{job['vid']}", True)
    end = time.time() + HD_WAIT
    while s["hq"] != 1:
        if s["hq"] == -1 or not s["enabled"] or time.time() > end:
            msg = "L’HD non è pronto (agente spento o occupato). Riprova, oppure togli la spunta «Aspetta l’HD»."
            for j in jobs.rows("SELECT id FROM jobs WHERE vid=? AND hd=1 AND state='queued'", (job["vid"],)):
                jobs.set(j["id"], state="error", detail=msg)      # stesso video sugli altri siti: inutile riaspettare
            raise RuntimeError(msg)
        if jobs.get(job["id"])["state"] == "cancelled":
            return
        jobs.set(job["id"], detail=f"Preparo l’HD… {s['progress']}%" if s["working"] else "Aspetto l’HD dal PC…")
        await asyncio.sleep(4)
        s = await asyncio.to_thread(studio_api, f"/api/hd/{job['vid']}")


async def media(job, as_video):
    """Il file da caricare, con un nome pulito: la copia si cancella a fine lavoro."""
    v = studio_row("SELECT file FROM videos WHERE id=? AND COALESCE(deleted,0)=0", (job["vid"],))
    if not v or not v["file"] or not os.path.exists(v["file"]):
        raise RuntimeError("Il file del video non c’è più.")
    ext = os.path.splitext(v["file"])[1].lower()
    folder = os.path.join(DATA, "upload")
    os.makedirs(folder, exist_ok=True)
    convert = ext == ".png" and as_video
    out = os.path.join(folder, f"SwipeReel_{job['vid']}_{job['id']}{'.mp4' if convert else ext}")

    def copy():
        if convert:
            with urllib.request.urlopen(f"{STUDIO}/api/video/{job['vid']}?as_video=1", timeout=180) as r, open(out, "wb") as f:
                shutil.copyfileobj(r, f)
        else:
            shutil.copyfile(v["file"], out)
    await asyncio.to_thread(copy)
    return out


async def finished(flow, job, page):
    """Mentre l'utente finisce a mano: conferma del sito, annullato o finestra chiusa."""
    if jobs.get(job["id"])["state"] == "cancelled":
        return "cancelled"
    return "closed" if page.is_closed() else await flow.done(page, {**job, "state": "help"})


async def run_job(job):
    jid, name, flow = job["id"], SITES[job["platform"]]["name"], flow_for(job)
    say = lambda t: jobs.set(jid, detail=t)
    page = path = None
    pressed = False
    try:
        if job["hd"]:
            jobs.set(jid, state="hd")
            await wait_hd(job)
        if jobs.get(jid)["state"] == "cancelled":
            return
        jobs.set(jid, state="uploading", detail=f"Apro {name}…")
        path = await media(job, flow.as_video)
        await br.start()
        ok = await br.logged(job["platform"])
        jobs.set_login(job["platform"], ok)
        if not ok:
            raise RuntimeError(f"Non hai ancora fatto l’accesso a {name}: apri 🔑 Accessi.")
        page = await br.ctx.new_page()
        await page.goto(flow.upload, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(3)
        try:
            say(f"Carico il video su {name}…")
            button = await flow.fill(page, job, path, say)
            if DRY_RUN:
                jobs.set(jid, state="done", detail="PROVA: tutto compilato, non pubblicato")
                return
            say("Pubblico…")
            await press(page, button, "Pubblica")
            pressed = True
            result = await until(lambda: flow.done(page, job), 240)
            if not result:
                raise NeedHelp("Ho premuto Pubblica ma non vedo la conferma: guarda la finestra.")
        except (NeedHelp, PlaywrightError) as e:
            print("social:", job["platform"], repr(e)[:400], flush=True)
            msg = str(e) if isinstance(e, NeedHelp) else f"La pagina di {name} è diversa dal previsto. {HANDOFF}"
            jobs.set(jid, state="help", detail=msg)
            if not page.is_closed():
                await br.focus(page)
            result = await until(lambda: finished(flow, job, page), HELP)
            if result == "cancelled":
                return
            if result == "closed":
                raise RuntimeError("La finestra è stata chiusa: controlla sul profilo se il video è uscito.")
            if not result:
                raise RuntimeError("Nessuna conferma entro 20 minuti: controlla sul profilo prima di riprovare.")
        jobs.set(jid, state="done", detail=f"Pubblicato su {name}", url=result if str(result).startswith("https://") else "")
    except Exception as e:
        print("social:", job["platform"], repr(e)[:400], flush=True)
        txt = str(e) if isinstance(e, RuntimeError) else "Errore: " + (str(e).splitlines() or [type(e).__name__])[0][:200]
        jobs.set(jid, state="error", detail=txt + (" Avevo già premuto Pubblica." if pressed else ""))
    finally:
        if page and not page.is_closed():
            with contextlib.suppress(Exception):
                await page.close()
        if path:
            with contextlib.suppress(OSError):
                os.remove(path)
        br.last = time.time()


async def worker():
    while True:
        try:
            nxt = jobs.rows("SELECT * FROM jobs WHERE state='queued' ORDER BY id LIMIT 1")
            if nxt:
                await run_job(nxt[0])
                continue
            wake.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(wake.wait(), 30)
            if br.alive and not br.viewers and time.time() - br.last > IDLE:
                await br.remember()
                await br.stop()
        except Exception as e:
            print("social: coda", repr(e)[:300], flush=True)
            await asyncio.sleep(5)


# --- copia da TikTok -------------------------------------------------------------------------------------------
SOURCES = os.path.join(DATA, "sources")
CURRENT_JS = open(os.path.join(ROOT, "server", "web", "tiktok-current.js"), encoding="utf8").read()
copy_wake: asyncio.Event = None


def tiktok_url(b):
    """Dal numero del video o da un link condiviso: solo indirizzi di TikTok."""
    vid = str(b.get("id") or "")
    if re.fullmatch(r"\d{15,25}", vid):
        return f"https://www.tiktok.com/@_/video/{vid}"
    for u in re.findall(r"https://\S+", str(b.get("url") or "")):
        host = urlsplit(u).hostname or ""
        if host == "tiktok.com" or host.endswith(".tiktok.com"):
            return u
    raise HTTPException(400, "Qui non c’è un video da copiare (le LIVE e le foto non si possono).")


async def session_file():
    """I cookie di TikTok del browser virtuale per yt-dlp: molti video si scaricano solo da collegati. Va cancellato subito."""
    await br.start()
    path = os.path.join(PROFILE, f"yt-{time.time_ns()}.txt")
    with open(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600), "w") as f:
        f.write("# Netscape HTTP Cookie File\n")
        for c in await br.ctx.cookies("https://www.tiktok.com"):
            f.write("\t".join((c["domain"], "TRUE" if c["domain"].startswith(".") else "FALSE", c["path"], "TRUE" if c["secure"] else "FALSE",
                               str(max(0, int(c["expires"]))), c["name"], c["value"])) + "\n")
    return path


async def download_tiktok(url):
    """-> (file, musica). Max 3 minuti e 200 MB."""
    os.makedirs(SOURCES, exist_ok=True)
    out, jar = os.path.join(SOURCES, f"tt_{time.time_ns()}.mp4"), await session_file()
    exe = shutil.which("yt-dlp") or os.path.expanduser("~/.local/bin/yt-dlp")
    try:
        p = await asyncio.create_subprocess_exec(
            exe, "--no-warnings", "--no-playlist", "--cookies", jar, "--max-filesize", "200M", "--match-filter", "duration <=? 180",
            "-f", "bv*+ba/b", "-S", "res:720,vcodec:h264", "--merge-output-format", "mp4", "-j", "--no-simulate", "-o", out, "--", url,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            text, err = await asyncio.wait_for(p.communicate(), 90)
        except asyncio.TimeoutError:
            p.kill()
            raise HTTPException(504, "Il download è troppo lento, riprova.")
    finally:
        with contextlib.suppress(OSError):
            os.remove(jar)
    if p.returncode or not os.path.exists(out):
        print("social: copia", err.decode("utf8", "replace")[-300:], flush=True)
        raise HTTPException(422, "Questo video non si può scaricare (privato, bloccato, foto o più lungo di 3 minuti).")
    try:
        i = json.loads(text.decode().strip().splitlines()[-1])
        track, artist = str(i.get("track") or ""), str(i.get("artist") or "")
    except (ValueError, IndexError):
        track = artist = ""
    known = track and artist and artist not in track        # «suono originale - autore» in tutte le lingue: non è una canzone
    return out, f"{track} - {artist}"[:90] if known else ""


def look(path):
    """Descrive il video con il modello di visione, passando dalla coda della scheda video (porta 11435): aspetta che si liberi."""
    import agent
    cfg = json.loads(studio_row("SELECT v FROM kv WHERE k='config'")["v"])
    return agent.describe_video(SimpleNamespace(cfg={**cfg, "ollama_url": "http://127.0.0.1:11435"}), path)


def copy_request(desc, music):
    """Testo della proposta: stessa scena, protagonista il cane. Senza parole che l'agente leggerebbe come «montaggio» o «foto»."""
    desc = re.sub(r"\b(edit\w*|modif\w*|image\w*|photo\w*|picture\w*|https?://\S+)\b", "", " ".join(desc.split()), flags=re.I)
    head = "Rifai questo video con il cane come unico protagonista al posto della persona: stessa scena, stesse azioni, stessa inquadratura. "
    tail = f" Musica: {music}." if music else ""
    return head + "Scena: " + desc[:780 - len(head) - len(tail) - 7] + tail


def propose(text):
    body = urllib.parse.urlencode({"text": text, "type": "video"}).encode()
    with urllib.request.urlopen(urllib.request.Request(STUDIO + "/api/proposals", body), timeout=30) as r:
        return json.load(r)["id"]


async def copier():
    """Una copia alla volta: guarda il video, poi la lascia all'agente come tua proposta."""
    def state(cid, s, d):
        jobs.db.execute("UPDATE copies SET state=?, detail=? WHERE id=?", (s, d, cid))
        jobs.db.commit()
    while True:
        c = next(iter(jobs.rows("SELECT * FROM copies WHERE state='wait' ORDER BY id LIMIT 1")), None)
        if not c:
            copy_wake.clear()
            await copy_wake.wait()
            continue
        path, _, music = c["src"].partition("|")
        state(c["id"], "look", "Guardo il video…")
        for left in range(9, -1, -1):
            try:
                pid = await asyncio.to_thread(propose, copy_request(await asyncio.to_thread(look, path), music))
                state(c["id"], "done", f"In coda dall’agente (proposta #{pid})")
                break
            except Exception as e:                         # di solito: la scheda video è occupata da un altro modello
                print("social: copia", repr(e)[:300], flush=True)
                state(c["id"], "look" if left else "error", "Aspetto che la scheda video si liberi…" if left else "Non sono riuscito a guardare il video.")
                if left:
                    await asyncio.sleep(60)
        with contextlib.suppress(OSError):
            os.remove(path)


def add_copy(path, music=""):
    cur = jobs.db.execute("INSERT INTO copies(created,src,state,detail) VALUES(?,?,'wait','In attesa')", (time.time(), f"{path}|{music}"))
    jobs.db.commit()
    copy_wake.set()
    return {"id": cur.lastrowid, "ok": True}


# --- API ---------------------------------------------------------------------------------------------------------
@contextlib.asynccontextmanager
async def lifespan(app):
    global jobs, wake, copy_wake
    jobs, wake, copy_wake = Jobs(JOBS_DB), asyncio.Event(), asyncio.Event()
    tasks = [asyncio.create_task(worker()), asyncio.create_task(copier())]
    yield
    for t in tasks:
        t.cancel()
    await br.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(tube_router)
TUBE_MEDIA = re.compile(r"/api/tube/[^/]+/(film|cover)")       # <video>, <img> e VideoView non possono mandare X-Token
TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))


def same_app(origin, host):
    """L'origine è una pagina di SwipeReel sullo stesso indirizzo?"""
    try:
        o = urlsplit(origin)
        return o.scheme == "http" and o.hostname == host and o.port in PORTS
    except ValueError:
        return False


def allowed(conn, tok):
    """None se può entrare, altrimenti il motivo. Vale per HTTP e WebSocket (che il browser non protegge da altri siti)."""
    try:
        ip = ipaddress.ip_address(conn.client.host)
    except (AttributeError, ValueError):
        return "indirizzo sconosciuto"
    if not ip.is_loopback and not any(ip in n for n in TAILNET):
        return "Gli accessi si aprono solo dal PC o con Tailscale attivo (qui viaggiano le tue password)."
    host = urlsplit("//" + conn.headers.get("host", "")).hostname or ""
    origin = conn.headers.get("origin")
    if origin and not same_app(origin, host):
        return "richiesta da un altro sito"
    if hmac.compare_digest((tok or "").encode(), token().encode()):
        return None
    # senza codice: solo il PC stesso, e solo dalle pagine di SwipeReel
    if ip.is_loopback and host in ("127.0.0.1", "localhost", "::1") and (origin or getattr(conn, "method", "") == "GET"):
        return None
    return "codice non valido"


@app.middleware("http")
async def guard(request: Request, call_next):
    host = urlsplit("//" + request.headers.get("host", "")).hostname or ""
    origin = request.headers.get("origin", "")
    if request.method == "OPTIONS":
        resp = JSONResponse({})
    elif request.url.path in ("/accessi", "/tiktok"):                 # pagina senza dati: il codice lo usa lei per le API
        resp = await call_next(request)
    else:
        tok = request.headers.get("x-token")
        if not tok and request.method == "GET" and TUBE_MEDIA.fullmatch(request.url.path):
            tok = request.query_params.get("t")
        why = allowed(request, tok)
        resp = JSONResponse({"detail": why}, 401 if why == "codice non valido" else 403) if why else await call_next(request)
    if origin and same_app(origin, host):
        resp.headers.update({"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "x-token, content-type",
                             "Access-Control-Allow-Methods": "GET, POST, DELETE" if request.url.path.startswith("/api/tube/") else "GET, POST",
                             "Vary": "Origin"})
    resp.headers["Cache-Control"] = "no-store"
    own = " ".join(f"http://{host}:{p}" for p in PORTS) if re.fullmatch(r"[\w.-]+", host) else "'none'"
    resp.headers["Content-Security-Policy"] = f"frame-ancestors {own}"      # nessun altro sito la può incorporare
    return resp


def site(platform):
    if platform not in SITES:
        raise HTTPException(404, "sito non supportato")
    return SITES[platform]


@app.get("/accessi")
def accessi_page():
    return FileResponse(os.path.join(ROOT, "server", "web", "accessi.html"))


@app.get("/tiktok")
def tiktok_page():
    return FileResponse(os.path.join(ROOT, "server", "web", "tiktok.html"))


@app.post("/api/tiktok/open")
async def tiktok_open(request: Request):
    """Apre «Per te» nel browser virtuale; l'audio si ascolta da /audio."""
    busy()
    ratio = float((await request.json()).get("ratio") or 0) if await request.body() else 0       # altezza/larghezza dello schermo
    try:
        await br.start(sound=True)
        if not await br.logged("tiktok"):
            raise HTTPException(409, "Prima fai l’accesso a TikTok da 🔑 Accessi.")
        page = next((p for p in br.ctx.pages if re.match(r"https://www\.tiktok\.com/(?!tiktokstudio)", p.url)), None) or br.ctx.pages[0]
        await br.focus(page)
        if ratio > 1.2:                                  # dal telefono: pagina stretta e alta (sotto i 560 punti TikTok non scorre)
            await br.cdp.send("Emulation.setDeviceMetricsOverride",
                              {"width": 560, "height": int(560 * min(ratio, 2.2)), "deviceScaleFactor": 1, "mobile": False})
        else:
            await br.cdp.send("Emulation.clearDeviceMetricsOverride")
        await page.goto("https://www.tiktok.com/foryou", wait_until="commit", timeout=45000)
    except (PlaywrightError, RuntimeError) as e:
        raise HTTPException(502, f"TikTok non si apre: {str(e).splitlines()[0][:150]}")
    return {"ok": True}


@app.post("/api/tiktok/copy")
async def tiktok_copy():
    """Copia il video che si vede ora nel browser virtuale."""
    if not br.alive or not re.match(r"https://www\.tiktok\.com/", br.page.url):
        raise HTTPException(409, "Apri prima TikTok.")
    return add_copy(*await download_tiktok(tiktok_url({"id": await br.page.evaluate(CURRENT_JS)})))


@app.post("/api/copy")
async def copy_link(request: Request):
    """Dal telefono: numero del video a schermo, oppure il link condiviso dall'app TikTok."""
    return add_copy(*await download_tiktok(tiktok_url(await request.json())))


@app.post("/api/copy/file")
async def copy_file(request: Request):
    """Un video scelto dalla galleria (il corpo della richiesta è il file)."""
    os.makedirs(SOURCES, exist_ok=True)
    path, size = os.path.join(SOURCES, f"tt_{time.time_ns()}.mp4"), 0
    try:
        with open(path, "wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > 300 * 2**20:
                    raise HTTPException(413, "Il video è troppo grande (massimo 300 MB).")
                f.write(part)
        p = await asyncio.create_subprocess_exec("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type",
                                                 "-of", "csv=p=0", path, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        if b"video" not in (await p.communicate())[0]:
            raise HTTPException(415, "Questo file non è un video.")
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(path)
        raise
    return add_copy(path)


@app.get("/api/copies")
async def copies():
    return jobs.rows("SELECT id,created,state,detail FROM copies ORDER BY id DESC LIMIT 20")


@app.get("/api/accounts")
async def accounts():
    if br.alive:
        with contextlib.suppress(PlaywrightError):
            await br.remember()
    ok = jobs.logins()
    return [{"id": p, "name": s["name"], "ok": ok.get(p, False)} for p, s in SITES.items()]


def busy():
    if jobs.rows("SELECT 1 FROM jobs WHERE state IN('uploading','help')"):
        raise HTTPException(409, "Sto pubblicando un video: aspetta che finisca.")


@app.post("/api/accounts/{platform}/open")
async def open_login(platform: str):
    s = site(platform)
    busy()
    try:
        await br.start()
        for p in br.ctx.pages[1:]:
            await p.close()
        await br.focus(br.ctx.pages[0])
        await br.page.goto(s["login"], wait_until="commit", timeout=45000)
    except (PlaywrightError, RuntimeError) as e:
        raise HTTPException(502, f"{s['name']} non si apre: {str(e).splitlines()[0][:150]}")
    return {"ok": True}


@app.post("/api/accounts/{platform}/logout")
async def logout(platform: str):
    """Esce dal sito solo in questo browser. YouTube usa l'account Google, quindi toglie anche quello."""
    s = site(platform)
    busy()
    await br.start()
    for d in [s["domain"]] + (["google.com", "google.it"] if platform == "youtube" else []):
        await br.ctx.clear_cookies(domain=re.compile(r"(^|\.)" + re.escape(d) + "$"))
    jobs.set_login(platform, False)
    return {"ok": True}


def enqueue(platform, b):
    """Mette in coda un video per un social. b: id, text, hd, kids, again."""
    s = site(platform)
    v = studio_row("SELECT id,title,description,kind,hq FROM videos WHERE id=? AND COALESCE(deleted,0)=0 AND status IN('liked','pending')",
                   (int(b.get("id", 0)),))
    if not v:
        raise HTTPException(404, "Questo video non c’è più.")
    if v["kind"] == "source":
        raise HTTPException(400, "È il video di un’altra persona: non si pubblica.")
    if not jobs.logins().get(platform):
        raise HTTPException(409, f"Prima fai l’accesso a {s['name']} da 🔑 Accessi.")
    old = jobs.rows("SELECT state FROM jobs WHERE vid=? AND platform=? AND state IN('queued','hd','uploading','help','done')", (v["id"], platform))
    if any(o["state"] != "done" for o in old):
        raise HTTPException(409, f"È già in pubblicazione su {s['name']}.")
    if old and not b.get("again"):
        raise HTTPException(409, f"Già pubblicato su {s['name']}.")
    text = str(b.get("text") or f"{v['title']}\n\n{v['description']}\n\n#SwipeReel #Shorts #TikTok #Reels").strip()
    if not re.search(r"#AI\b", text, re.I):
        text = text[:1900] + " #AI"
    jid = jobs.add(vid=v["id"], platform=platform, title=v["title"], text=text, hd=int(bool(b.get("hd", True)) and v["hq"] != 1),
                   kids=int(bool(b.get("kids"))))
    wake.set()
    return jobs.get(jid)


@app.post("/api/publish")
async def publish(request: Request):
    b = await request.json()
    return enqueue(str(b.get("platform", "")), b)


@app.get("/api/settings")
async def get_settings():
    return jobs.prefs()


@app.post("/api/settings")
async def set_settings(request: Request):
    b, new = await request.json(), {}
    if "targets" in b:
        new["targets"] = [p for p in SITES if p in list(b["targets"])]
    new.update({k: bool(b[k]) for k in ("hd", "kids", "tube_night") if k in b})
    if "tube_hour" in b:
        if not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", str(b["tube_hour"])):
            raise HTTPException(400, "Orario non valido: scrivilo come 01:00.")
        new["tube_hour"] = str(b["tube_hour"])
    jobs.set_prefs(new)
    return jobs.prefs()


@app.post("/api/share")
async def share(request: Request):
    """Il tasto 📤 al centro: pubblica sui social scelti nelle Impostazioni."""
    p, out = jobs.prefs(), []
    if not p["targets"]:
        raise HTTPException(409, "Scegli prima su quali social pubblicare: ⚙️ Impostazioni.")
    vid = (await request.json()).get("id", 0)
    for t in p["targets"]:
        try:
            out.append({"platform": t, "name": SITES[t]["name"], "job": enqueue(t, {"id": vid, "hd": p["hd"], "kids": p["kids"]})["id"], "error": ""})
        except HTTPException as e:
            out.append({"platform": t, "name": SITES[t]["name"], "job": 0, "error": e.detail})
    return out


@app.get("/api/jobs")
async def job_list():
    return jobs.rows("SELECT id,created,vid,platform,title,state,detail,url FROM jobs ORDER BY id DESC LIMIT 30")


@app.post("/api/jobs/{jid}/cancel")
async def cancel(jid: int):
    j = jobs.get(jid)
    if not j or j["state"] not in ("queued", "hd", "help"):
        raise HTTPException(409, "Non si può più annullare.")
    jobs.set(jid, state="cancelled", detail="Annullato")
    return {"ok": True}


@app.websocket("/audio")
async def audio_live(ws: WebSocket):
    """Quello che si sente nel browser virtuale, in diretta."""
    await ws.accept()
    q = None
    try:
        hello = await asyncio.wait_for(ws.receive_json(), 10)
        why = allowed(ws, str(hello.get("t") or ""))
        if why:
            await ws.close(4403, why[:60])
            return
        q = audio.add(ws)
        while True:
            await asyncio.wait_for(ws.send_bytes(await asyncio.wait_for(q.get(), 15)), 10)
    except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, AttributeError, RuntimeError):
        pass
    finally:
        audio.listeners.discard(q)


@app.websocket("/live")
async def live(ws: WebSocket):
    """Finestra del browser virtuale: fuori vanno le immagini, dentro mouse e tastiera."""
    await ws.accept()
    inside = False
    try:
        hello = await asyncio.wait_for(ws.receive_json(), 10)      # il codice viaggia qui, non nell'indirizzo
        why = allowed(ws, str(hello.get("t") or ""))
        if why:
            await ws.close(4403, why[:60])
            return
        inside = True
        await br.watch(ws)
        while True:
            m = await ws.receive_json()
            with contextlib.suppress(PlaywrightError):
                await br.input(m)
    except WebSocketDisconnect:
        pass
    except (asyncio.TimeoutError, ValueError, TypeError, AttributeError, RuntimeError, PlaywrightError) as e:
        print("social: finestra", type(e).__name__, str(e).splitlines()[:1], flush=True)
        with contextlib.suppress(Exception):
            await ws.close(1011)
    finally:
        if inside:
            await br.unwatch(ws)
