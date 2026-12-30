"""Database SQLite + configurazione. Tutto in data/ (ignorato da git)."""
import json, os, secrets, sqlite3, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
VIDEOS = os.path.join(DATA, "videos")      # video da giudicare
LIKED = os.path.join(DATA, "liked")        # video con pollice in su (salvati)
FACES = os.path.join(DATA, "faces")        # foto del volto
CHARACTERS = os.path.join(DATA, "characters")   # foto delle persone/animali secondari (opzionali)
for d in (DATA, VIDEOS, LIKED, FACES, CHARACTERS):
    os.makedirs(d, exist_ok=True)

DEFAULTS = {
    "enabled": False,
    "token": "",
    "model": "coffeemeist3r/qwen4-35b-iq2xxs:latest",
    "ollama_url": "http://127.0.0.1:11434",
    "dog_share": 0.3,         # quota di video/foto col cane protagonista
    "dog_cameo": 0.25,        # quota col cane solo di contorno (il resto: senza cane)
    "photo_share": 0.3,       # quota di FOTO assurde (0 = solo video, 1 = solo foto)
    "engine": "h3",           # motore dei video: h3 (MiniMax H3) oppure ltx
    "max_queue": 1000,         # il worker si mette in pausa con tanti video non ancora giudicati
    "min_free_gb": 8,         # si ferma se il disco ha meno spazio libero
    "seconds": 10,
    "width": 576,
    "height": 1024,
    "notes": "",              # indicazioni libere dell'utente per l'agente (temi, cose da evitare)
    "port": 8787,
    "timer": {"on": False, "start": "09:00", "stop": "23:00"},   # accensione/spegnimento automatico dell'agente
    "vision_model": "qwen3-vl:30b-a3b",   # descrive la tua foto (capelli, vestiti, sfondo) per tenere l'identita'
    "trends_manual": "",      # trend scritti a mano (balletti, suoni, formati) che l'agente deve tenere d'occhio
    "search_url": "",         # opzionale: istanza SearXNG tua, es. http://127.0.0.1:8888 (ricerca web dei trend)
}


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(os.path.join(DATA, "studio.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS videos(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              created REAL, title TEXT, description TEXT, tags TEXT,
              clip1 TEXT, clip2 TEXT, status TEXT DEFAULT 'pending', file TEXT, voted REAL,
              source_url TEXT, comment TEXT, comment_status TEXT DEFAULT '', platform TEXT DEFAULT '', published_at TEXT);
            CREATE TABLE IF NOT EXISTS proposals(
              id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, text TEXT, reference TEXT,
              status TEXT DEFAULT 'pending', video_id INTEGER, type TEXT DEFAULT 'video');
            CREATE TABLE IF NOT EXISTS reports(
              id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, text TEXT, video_id INTEGER,
              video_title TEXT, info TEXT, status TEXT DEFAULT 'open');
            CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS log(t REAL, msg TEXT);
            CREATE TABLE IF NOT EXISTS trendcards(
              id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, kind TEXT, title TEXT, description TEXT,
              status TEXT DEFAULT 'pending', voted REAL);
            CREATE TABLE IF NOT EXISTS thoughts(
              id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, kind TEXT, title TEXT, body TEXT);
            CREATE TABLE IF NOT EXISTS characters(
              id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, name TEXT, description TEXT, photo TEXT);
            """)
            # motivo del voto: chip scelti, testo scritto/trascritto dal vocale, file audio
            for tbl, col in (("videos", "reason_tags TEXT"), ("videos", "reason_text TEXT"),
                             ("videos", "reason_audio TEXT"), ("proposals", "source TEXT"),
                             ("videos", "hq INTEGER DEFAULT 0"), ("videos", "kind TEXT DEFAULT 'video'"),
                             ("videos", "deleted INTEGER DEFAULT 0"), ("trendcards", "genre TEXT"),
                             ("trendcards", "bpm INTEGER"), ("videos", "plan TEXT"),
                             ("videos", "source_url TEXT"), ("videos", "comment TEXT"),
                             ("videos", "comment_status TEXT"), ("videos", "platform TEXT"),
                             ("videos", "published_at TEXT")):
                try:
                    self.db.execute(f"ALTER TABLE {tbl} ADD COLUMN {col}")
                except sqlite3.OperationalError:
                    pass
            self.db.commit()
        self.cfg = dict(DEFAULTS)
        saved = self.kv_get("config")
        if saved:
            self.cfg.update(json.loads(saved))
        if not self.cfg["token"]:
            self.cfg["token"] = secrets.token_urlsafe(6)
        self.save_cfg()

    # --- config -------------------------------------------------------------
    def save_cfg(self):
        self.kv_set("config", json.dumps(self.cfg))

    def kv_get(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default

    def kv_set(self, k, v):
        with self.lock:
            self.db.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
            self.db.commit()

    # --- log ----------------------------------------------------------------
    def log(self, msg):
        print(time.strftime("%H:%M:%S"), msg, flush=True)
        with self.lock:
            self.db.execute("INSERT INTO log VALUES(?,?)", (time.time(), msg[:500]))
            self.db.execute("DELETE FROM log WHERE t < ?", (time.time() - 3 * 86400,))
            self.db.commit()

    def recent_log(self, n=30):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT t,msg FROM log ORDER BY t DESC LIMIT ?", (n,))]

    # --- pensieri dell'agente: cosa pensa e cosa fa (sezione "Thinking" dell'app) ---------
    def think(self, kind, title, body=""):
        with self.lock:
            self.db.execute("INSERT INTO thoughts(t,kind,title,body) VALUES(?,?,?,?)",
                            (time.time(), kind, title[:200], (body or "")[:4000]))
            self.db.execute("DELETE FROM thoughts WHERE t < ?", (time.time() - 3 * 86400,))
            self.db.commit()

    def thoughts(self, after=0, limit=60):
        with self.lock:
            rows = self.db.execute("SELECT * FROM thoughts WHERE id>? ORDER BY id DESC LIMIT ?", (after, limit)).fetchall()
        return [dict(r) for r in rows]

    # --- video --------------------------------------------------------------
    def add_video(self, title, description, tags, clip1, clip2, file, kind="video", plan=None):
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO videos(created,title,description,tags,clip1,clip2,file,kind,plan) VALUES(?,?,?,?,?,?,?,?,?)",
                (time.time(), title, description, json.dumps(tags, ensure_ascii=False), clip1, clip2, file, kind,
                 json.dumps(plan, ensure_ascii=False) if plan is not None else None))
            self.db.commit()
            return cur.lastrowid

    def get(self, vid):
        with self.lock:
            r = self.db.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
        return dict(r) if r else None

    def list(self, status, limit=50, order="ASC"):
        with self.lock:
            rows = self.db.execute(
                f"SELECT * FROM videos WHERE status=? AND COALESCE(deleted,0)=0 ORDER BY id {order} LIMIT ?", (status, limit)).fetchall()
        return [dict(r) for r in rows]

    def count(self, status):
        """Come list(): quelli eliminati non contano, altrimenti restano «da giudicare» video che non si vedono."""
        with self.lock:
            return self.db.execute("SELECT COUNT(*) c FROM videos WHERE status=? AND COALESCE(deleted,0)=0", (status,)).fetchone()["c"]

    def set_status(self, vid, status, file=None):
        with self.lock:
            if file:
                self.db.execute("UPDATE videos SET status=?, voted=?, file=? WHERE id=?", (status, time.time(), file, vid))
            else:
                self.db.execute("UPDATE videos SET status=?, voted=? WHERE id=?", (status, time.time(), vid))
            self.db.commit()

    def mark_deleted(self, vid):
        """Eliminato dai preferiti: sparisce dalle liste, ma il 'mi piace' resta come segnale per l'agente."""
        with self.lock:
            self.db.execute("UPDATE videos SET deleted=1 WHERE id=?", (vid,))
            self.db.commit()

    # --- bozze -> alta qualita': prima i piaciuti, poi quelli da giudicare ---------------------
    def request_hd(self, vid):
        """Dal tasto Scarica: questo elemento passa in testa alla coda dell'HD (e se un HD precedente era fallito, riprova)."""
        with self.lock:
            self.db.execute("UPDATE videos SET hq=0 WHERE id=? AND COALESCE(hq,0)=-1", (vid,))
            self.db.commit()
        self.kv_set("hq_first", str(vid))

    def next_hq(self):
        first = self.kv_get("hq_first", "")
        if first:
            with self.lock:
                r = self.db.execute("SELECT * FROM videos WHERE id=? AND COALESCE(hq,0)=0 AND COALESCE(deleted,0)=0 "
                                    "AND status IN ('liked','pending') AND file IS NOT NULL", (int(first),)).fetchone()
            if r:
                return dict(r)
            self.kv_set("hq_first", "")
        with self.lock:
            # prima i piaciuti, poi le bozze nell'ordine in cui le vedi sul telefono
            r = self.db.execute("SELECT * FROM videos WHERE status IN ('liked','pending') AND COALESCE(kind,'video')<>'source' "
                                "AND COALESCE(hq,0)=0 AND COALESCE(deleted,0)=0 AND file IS NOT NULL "
                                "ORDER BY (status='liked') DESC, voted, id LIMIT 1").fetchone()
        return dict(r) if r else self.next_redo()

    def next_redo(self):
        """Vecchi HD dei preferiti da rifare (lista in kv 'hq_redo'): passano solo quando non c'e' altro in coda."""
        ids = [int(x) for x in self.kv_get("hq_redo", "").split(",") if x]
        while ids:
            with self.lock:
                r = self.db.execute("SELECT * FROM videos WHERE id=? AND status='liked' AND hq=1 AND COALESCE(deleted,0)=0 "
                                    "AND file IS NOT NULL AND file NOT LIKE '%!_hd!_hd.mp4' ESCAPE '!'", (ids[0],)).fetchone()
            if r:
                return dict(r)
            ids.pop(0)                              # gia' rifatto, fallito o eliminato
            self.kv_set("hq_redo", ",".join(map(str, ids)))
        return None

    def set_hq(self, vid, file, was):
        """Salva l'HD solo se il video e' ancora quello di partenza (dal telefono puoi votarlo nel frattempo)."""
        with self.lock:
            cur = self.db.execute("UPDATE videos SET file=?, hq=1 WHERE id=? AND file=? AND status IN ('liked','pending') "
                                  "AND COALESCE(deleted,0)=0", (file, vid, was))
            self.db.commit()
            return cur.rowcount == 1

    def fail_hq(self, vid):
        with self.lock:
            self.db.execute("UPDATE videos SET hq=-1 WHERE id=?", (vid,))
            self.db.commit()

    # --- schede trend / balli / musica: l'agente le elenca, tu rispondi con lo swipe -----------------
    def add_trendcard(self, kind, title, description, genre="", bpm=0):
        with self.lock:
            if self.db.execute("SELECT 1 FROM trendcards WHERE lower(title)=lower(?)", (title,)).fetchone():
                return None
            cur = self.db.execute("INSERT INTO trendcards(created,kind,title,description,genre,bpm) VALUES(?,?,?,?,?,?)",
                                  (time.time(), kind, title[:80], description[:400], genre, int(bpm or 0)))
            self.db.commit()
            return cur.lastrowid

    def trendcards(self, status="pending", limit=50):
        with self.lock:
            rows = self.db.execute("SELECT * FROM trendcards WHERE status=? ORDER BY id LIMIT ?", (status, limit)).fetchall()
        return [dict(r) for r in rows]

    def get_trendcard(self, tid):
        with self.lock:
            r = self.db.execute("SELECT * FROM trendcards WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None

    def expire_trendcards(self, max_age=2 * 3600):
        """Domande rimaste senza risposta: scadono e l'agente va avanti da solo coi suoi gusti."""
        with self.lock:
            n = self.db.execute("UPDATE trendcards SET status='expired' WHERE status='pending' AND created < ?",
                                (time.time() - max_age,)).rowcount
            self.db.commit()
        return n

    def count_trendcards(self, status="pending"):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM trendcards WHERE status=?", (status,)).fetchone()[0]

    def vote_trendcard(self, tid, status):
        with self.lock:
            self.db.execute("UPDATE trendcards SET status=?, voted=? WHERE id=? AND status='pending'", (status, time.time(), tid))
            self.db.commit()

    def known_trend_titles(self, n=60):
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT title FROM trendcards ORDER BY id DESC LIMIT ?", (n,))]

    # --- segnalazioni dall'app (cosa non va): le leggo per correggere --------------------------
    def add_report(self, text, video_id=0, video_title="", info=""):
        with self.lock:
            cur = self.db.execute("INSERT INTO reports(created,text,video_id,video_title,info) VALUES(?,?,?,?,?)",
                                  (time.time(), text, video_id, video_title, info))
            self.db.commit()
            return cur.lastrowid

    def reports(self, status=None, limit=100):
        q, args = "SELECT * FROM reports", []
        if status:
            q += " WHERE status=?"; args.append(status)
        with self.lock:
            rows = self.db.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit]).fetchall()
        return [dict(r) for r in rows]

    def set_report_status(self, rid, status):
        with self.lock:
            self.db.execute("UPDATE reports SET status=? WHERE id=?", (status, rid))
            self.db.commit()

    # --- persone secondarie (opzionali): il cane, amici, altri partecipanti -----------------------------
    def add_character(self, name, description="", photo=""):
        with self.lock:
            cur = self.db.execute("INSERT INTO characters(created,name,description,photo) VALUES(?,?,?,?)",
                                  (time.time(), name[:60], description[:500], photo or ""))
            self.db.commit()
            return cur.lastrowid

    def characters(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM characters ORDER BY id")]

    def get_character(self, cid):
        with self.lock:
            r = self.db.execute("SELECT * FROM characters WHERE id=?", (cid,)).fetchone()
        return dict(r) if r else None

    def delete_character(self, cid):
        with self.lock:
            r = self.db.execute("SELECT * FROM characters WHERE id=?", (cid,)).fetchone()
            if not r:
                return None
            self.db.execute("DELETE FROM characters WHERE id=?", (cid,))
            self.db.commit()
            return dict(r)

    # --- proposte dell'utente (hanno la precedenza sulle idee dell'agente) ---------------------
    def add_proposal(self, text, reference="", source="", type="video"):
        """source = percorso di un video da MODIFICARE (montaggio); vuoto = video nuovo.
        type = 'video' o 'photo'."""
        with self.lock:
            cur = self.db.execute("INSERT INTO proposals(created,text,reference,source,type) VALUES(?,?,?,?,?)",
                                  (time.time(), text, reference, source, type))
            self.db.commit()
            return cur.lastrowid

    def next_proposal(self):
        first = self.kv_get("prop_first", "")
        with self.lock:
            r = None
            for pid in [x for x in first.split(",") if x.strip().isdigit()]:
                r = self.db.execute("SELECT * FROM proposals WHERE id=? AND status='pending'", (int(pid),)).fetchone()
                if r:
                    break
            if not r:
                r = self.db.execute("SELECT * FROM proposals WHERE status='pending' ORDER BY id LIMIT 1").fetchone()
        return dict(r) if r else None

    def finish_proposal(self, pid, video_id=None, status="done"):
        with self.lock:
            self.db.execute("UPDATE proposals SET status=?, video_id=? WHERE id=?", (status, video_id, pid))
            self.db.commit()

    def proposals(self, limit=30):
        with self.lock:
            rows = self.db.execute("SELECT * FROM proposals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def delete_proposal(self, pid):
        with self.lock:
            self.db.execute("DELETE FROM proposals WHERE id=? AND status='pending'", (pid,))
            self.db.commit()

    def set_reason(self, vid, tags=None, text=None, audio=None):
        """Aggiunge/aggiorna il motivo del voto (si puo' chiamare piu' volte: chip, poi testo, poi trascrizione)."""
        with self.lock:
            if tags is not None:
                self.db.execute("UPDATE videos SET reason_tags=? WHERE id=?", (json.dumps(tags, ensure_ascii=False), vid))
            if text is not None:
                self.db.execute("UPDATE videos SET reason_text=? WHERE id=?", (text, vid))
            if audio is not None:
                self.db.execute("UPDATE videos SET reason_audio=? WHERE id=?", (audio, vid))
            self.db.commit()

    def recent_titles(self, n=20):
        with self.lock:
            return [r["title"] for r in self.db.execute("SELECT title FROM videos WHERE COALESCE(kind,'video')<>'source' ORDER BY id DESC LIMIT ?", (n,))]

    def votes(self, status, n):
        with self.lock:
            rows = self.db.execute(
                "SELECT title,description,tags,reason_tags,reason_text FROM videos WHERE status=? AND COALESCE(kind,'video')<>'source' "
                "ORDER BY voted DESC LIMIT ?", (status, n)).fetchall()
        return [dict(r) for r in rows]

    def total_votes(self):
        return self.count("liked") + self.count("disliked")

    # --- credenziali pubblicazione (le metti tu; mai restituite in chiaro dalle GET) ----
    def set_credential(self, k, v):
        with self.lock:
            self.db.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
            self.db.commit()

    def get_credential(self, k, default=None):
        v = os.environ.get(k)
        if v:
            return v
        with self.lock:
            r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default

    # --- video da commentare (link TikTok / YouTube Shorts) -----------------------------
    def add_source_video(self, title, description, file, source_url, platform):
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO videos(created,title,description,tags,status,file,source_url,platform,kind,comment_status) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (time.time(), title, description, json.dumps(["source"], ensure_ascii=False), 'pending',
                 file, source_url, platform, 'source', 'pending'))
            self.db.commit()
            return cur.lastrowid

    def get_source(self, vid):
        with self.lock:
            r = self.db.execute("SELECT * FROM videos WHERE id=? AND kind='source'", (vid,)).fetchone()
        return dict(r) if r else None

    def set_comment(self, vid, comment, status):
        with self.lock:
            self.db.execute("UPDATE videos SET comment=?, comment_status=? WHERE id=?",
                            (comment, status, vid))
            self.db.commit()

    def set_published(self, vid):
        with self.lock:
            self.db.execute("UPDATE videos SET comment_status='published', published_at=? WHERE id=?",
                            (time.time(), vid))
            self.db.commit()

    def next_source(self):
        """Il prossimo video incollato che aspetta ancora il commento."""
        with self.lock:
            r = self.db.execute("SELECT * FROM videos WHERE kind='source' AND status='pending' AND COALESCE(deleted,0)=0 "
                                "AND COALESCE(comment,'')='' ORDER BY id LIMIT 1").fetchone()
        return dict(r) if r else None

    def sources(self, limit=20):
        with self.lock:
            rows = self.db.execute("SELECT id,title,platform,source_url,comment,comment_status,status FROM videos "
                                   "WHERE kind='source' ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def feed(self, limit=6):
        """Cosa c'e' da giudicare: prima i tuoi link col commento pronto; quelli senza commento aspettano."""
        with self.lock:
            rows = self.db.execute("SELECT * FROM videos WHERE status='pending' AND COALESCE(deleted,0)=0 "
                                   "AND NOT (COALESCE(kind,'video')='source' AND COALESCE(comment,'')='') "
                                   "ORDER BY (COALESCE(kind,'video')='source') DESC, id LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
