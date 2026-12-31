"""SwipeTube: i film orizzontali lunghi, uno a notte. Qui si leggono e si cancellano soltanto: li crea il generatore.

Un film è una cartella data/tube/<id>/ con meta.json, film.mp4 (1920x1080) e cover.jpg (16:9).
Le cartelle senza meta.json (per esempio quelle di lavoro) non si vedono e non si toccano.
L'accesso lo controlla social.py: codice in X-Token, oppure ?t= solo per film e copertina.
"""
import json, math, os, re, shutil

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

TUBE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "tube")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")           # niente barre e niente punto iniziale: non si esce da data/tube
router = APIRouter(prefix="/api/tube")


def text(v):
    return str(v or "").encode("utf-8", "replace").decode()


def number(v):
    try:
        n = float(v)
    except (TypeError, ValueError, OverflowError):
        return 0
    return n if math.isfinite(n) and n > 0 else 0


def film(fid):
    """I dati di un film, o None se la cartella non c'è, non è un film o meta.json è scritto a metà."""
    d = os.path.join(TUBE, fid)
    if not ID.fullmatch(fid) or os.path.islink(d):
        return None
    try:
        with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(m, dict):
        return None
    state = m.get("state") if m.get("state") in ("generating", "ready", "error") else "generating"   # nel dubbio non si cancella
    scenes = m.get("scenes") if isinstance(m.get("scenes"), list) else []
    return {
        "id": fid, "title": text(m.get("title")) or "Film senza titolo", "description": text(m.get("description")),
        "created": number(m.get("created")), "state": state, "progress": int(min(number(m.get("progress")), 100)),
        "detail": text(m.get("detail")), "seconds": number(m.get("seconds")),
        "scenes": [{"n": int(number(s.get("n"))), "title": text(s.get("title")), "text": text(s.get("text"))}
                   for s in scenes if isinstance(s, dict)],
        # mentre lo genera il file può essere a metà: si offre solo a lavoro finito
        "has_film": state != "generating" and os.path.isfile(os.path.join(d, "film.mp4")),
        "has_cover": os.path.isfile(os.path.join(d, "cover.jpg")),
    }


def found(fid):
    f = film(fid)
    if not f:
        raise HTTPException(404, "Questo film non c’è più.")
    return f


@router.get("")
def films():
    names = os.listdir(TUBE) if os.path.isdir(TUBE) else []
    return sorted(filter(None, map(film, names)), key=lambda f: (f["created"], f["id"]), reverse=True)


@router.get("/{fid}/film")
def video(fid: str, download: bool = False):
    f = found(fid)
    if not f["has_film"]:
        raise HTTPException(404, "Il film non è ancora pronto.")
    path = os.path.join(TUBE, fid, "film.mp4")
    if not download:
        return FileResponse(path, media_type="video/mp4")           # FileResponse gestisce da sola le richieste Range
    # la pagina web sta su un'altra porta, dove l'attributo «download» non vale: il nome lo dà il server
    name = " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', " ", f["title"]).split()).strip(". ")[:60].rstrip(". ")
    return FileResponse(path, media_type="video/mp4", filename=(name or "SwipeTube") + ".mp4")


@router.get("/{fid}/cover")
def cover(fid: str):
    if not found(fid)["has_cover"]:
        raise HTTPException(404, "Copertina non ancora pronta.")
    return FileResponse(os.path.join(TUBE, fid, "cover.jpg"), media_type="image/jpeg")


@router.delete("/{fid}")
def delete(fid: str):
    if found(fid)["state"] not in ("ready", "error"):
        raise HTTPException(409, "Il film è ancora in lavorazione: aspetta che finisca.")
    shutil.rmtree(os.path.join(TUBE, fid))
    return {"ok": True}
