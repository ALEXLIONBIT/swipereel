#!/usr/bin/env python3
"""Ritaglia la persona dalla foto (sfondo uniforme) e la mette sopra uno sfondo diverso.
Uso:  compose.py cutout FOTO OUT.png
      compose.py paste  CUTOUT.png SFONDO OUT.png [--w 576 --h 1024]
Gira con il python di ComfyUI (ha numpy + opencv + pillow)."""
import os
import sys
import cv2
import numpy as np


def cutout(src, out):
    im = cv2.imread(src)
    h, w = im.shape[:2]
    # sfondo = colore uniforme molto saturo, stimato dai bordi (chroma a*, b* in Lab) e indipendente dalla luminosita'
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV).astype(np.float32)
    b = max(8, h // 40)
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    wall = np.median(border, axis=0)
    dchroma = np.linalg.norm(lab[:, :, 1:] - wall[1:], axis=2)          # distanza solo di colore
    near_wall = np.clip(1 - (dchroma - 10) / 10, 0, 1)                    # 1 = stesso colore del muro
    bright = np.clip((hsv[:, :, 2] - 70) / 30, 0, 1)                      # le zone scure (capelli) non sono muro
    m = 1 - near_wall * bright
    m8 = (m > 0.5).astype(np.uint8)
    # tieni solo il pezzo piu' grande e riempi i buchi (labbra, riflessi)
    n, lbl, st, _ = cv2.connectedComponentsWithStats(m8)
    if n > 1:
        m8 = (lbl == 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])).astype(np.uint8)
    m8 = cv2.morphologyEx(m8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    inv = (1 - m8).astype(np.uint8)
    n, lbl, st, _ = cv2.connectedComponentsWithStats(inv)
    for i in range(1, n):                       # componenti di "sfondo" che non toccano il bordo = buchi
        x, y, ww, hh, _a = st[i]
        if x > 0 and y > 0 and x + ww < w and y + hh < h:
            m8[lbl == i] = 1
    alpha = cv2.GaussianBlur(m8.astype(np.float32), (0, 0), 1.6)
    # niente sbavatura rossa sui bordi: scurisci/sfuma verso il colore interno
    rgba = np.dstack([im, (alpha * 255).astype(np.uint8)])
    ys, xs = np.where(m8 > 0)
    cv2.imwrite(out, rgba)
    print(f"cutout {out} frac={m8.mean():.2f} bbox=({xs.min()},{ys.min()},{xs.max()},{ys.max()}) size={w}x{h}")


def subject(src, out):
    """Ritaglia un soggetto (es. il cane) da una foto con qualsiasi sfondo: BiRefNet di ComfyUI, su CPU."""
    comfy_dir = os.path.expanduser("~/ComfyUI")
    sys.path.insert(0, comfy_dir)
    import torch
    from comfy.cli_args import args
    args.cpu = True                                   # la GPU resta libera per chi sta generando o giocando
    from comfy.bg_removal_model import load
    model = load(os.path.join(comfy_dir, "models/background_removal/birefnet.safetensors"))
    im = cv2.imread(src)
    rgb = torch.from_numpy(cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / 255)[None]
    with torch.no_grad():
        mask = model.encode_image(rgb)[0].float().cpu().numpy()
    solid = (mask > 0.5).astype(np.uint8)
    n, lbl, st, _ = cv2.connectedComponentsWithStats(solid)
    if n < 2:
        raise SystemExit("nessun soggetto trovato")
    big = 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])
    x, y, w, h = st[big][:4]
    keep = cv2.dilate((lbl == big).astype(np.uint8), np.ones((9, 9), np.uint8))
    alpha = np.clip(mask * keep, 0, 1)
    mean = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[:, :, 2][lbl == big].mean()
    if mean < 125:                                    # foto scura (di notte): la schiarisco
        gamma = max(0.6, float(np.log(125 / 255) / np.log(max(mean, 20) / 255)))
        im = (np.power(im / 255.0, gamma) * 255).astype(np.uint8)
    rgba = np.dstack([im, (alpha * 255).astype(np.uint8)])
    cv2.imwrite(out, rgba[y:y + h, x:x + w])
    print("subject", out)


def add(canvas_path, subj_png, out, frac=0.47):
    """Appoggia il soggetto ritagliato in basso a destra, sopra il fotogramma gia' composto."""
    canvas = cv2.imread(canvas_path)
    if frac > 0.6:                                    # il cane e' il protagonista: fotogramma a misura di video
        r = max(576 / canvas.shape[1], 1024 / canvas.shape[0])
        canvas = cv2.resize(canvas, None, fx=r, fy=r)
        oy, ox = (canvas.shape[0] - 1024) // 2, (canvas.shape[1] - 576) // 2
        canvas = canvas[oy:oy + 1024, ox:ox + 576]
    canvas = canvas.astype(np.float32)
    H, W = canvas.shape[:2]
    a = cv2.imread(subj_png, cv2.IMREAD_UNCHANGED)
    s = min(frac * W / a.shape[1], (0.65 if frac > 0.6 else 0.40) * H / a.shape[0])
    a = cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    h, w = a.shape[:2]
    al = a[:, :, 3:].astype(np.float32) / 255
    canvas[H - h:, W - w:] = a[:, :, :3] * al + canvas[H - h:, W - w:] * (1 - al)
    cv2.imwrite(out, canvas.astype(np.uint8))
    print("add", out)


def paste(cut_png, bg_path, out, torso_rgb=(40, 40, 50), mode="video", W=576, H=1024):
    """Incolla testa e collo (senza vestiti) sull'ambiente: il vestito lo decide la gag, non la foto."""
    a = cv2.imread(cut_png, cv2.IMREAD_UNCHANGED)
    h, w = a.shape[:2]
    al = a[:, :, 3].astype(np.float32) / 255
    solid = (al > 0.5).astype(np.uint8)
    bgr = a[:, :, :3].astype(np.int32)
    al = cv2.GaussianBlur(cv2.erode(al, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))), (0, 0), 1.2)   # via i pixel misti col muro
    # i capelli scuri riflettono il muro rosso: porta il rapporto R/G a quello di un castano naturale
    v = bgr.max(axis=2)
    dark = v < 120
    bgr[:, :, 2] = np.where(dark, np.minimum(bgr[:, :, 2], (bgr[:, :, 1] * 1.45 + 3).astype(np.int32)), bgr[:, :, 2])
    rows = np.where(solid.sum(axis=1) > 0)[0]
    y0 = int(rows.min())
    widths = solid.sum(axis=1)
    hw = int(widths[y0:y0 + int(0.45 * (h - y0))].max())                  # larghezza massima dei capelli
    cut_y, fade = y0 + 1.01 * hw, 0.07 * hw        # fino al collo, senza il colletto della maglietta originale
    ys = np.arange(h, dtype=np.float32)[:, None]
    al = al * np.clip((cut_y + fade - ys) / fade, 0, 1)
    xs = np.where(solid.max(axis=0) > 0)[0]
    cx = float((xs.min() + xs.max()) / 2)
    # ritaglia la testa e scala: capelli larghi ~70% del fotogramma, in alto al 20%
    top, bottom = y0, int(min(h, cut_y + fade))
    s = {"photo": 0.92, "photo2": 0.62}.get(mode, 0.70) * W / hw       # nelle foto la testa e' piu' grande
    head = cv2.resize(bgr[top:bottom].astype(np.uint8), None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    hal = cv2.resize(al[top:bottom], None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    bg = cv2.imread(bg_path)
    r = max(W / bg.shape[1], H / bg.shape[0])
    bg = cv2.resize(bg, None, fx=r, fy=r, interpolation=cv2.INTER_AREA)
    oy, ox = (bg.shape[0] - H) // 2, (bg.shape[1] - W) // 2
    canvas = bg[oy:oy + H, ox:ox + W].astype(np.float32)
    x = int(W * (0.32 if mode == "photo2" else 0.5) - cx * s)
    y = int(0.20 * H)
    if mode.startswith("photo"):                     # foto: testa in basso, il collo esce dal bordo (nessun busto finto)
        y = int(H - (cut_y - top) * s + 4)
    hh, hwid = head.shape[:2]
    # busto sagomato: spalle e petto del colore del vestito, cosi' il primo fotogramma ha un corpo e LTX non lo "inventa"
    nb = y + (cut_y - top) * s                      # dove finisce il collo incollato
    if mode.startswith("photo"):
        torso_rgb = None
    if torso_rgb is None:
        half_neck = sh_y = 0
    half_neck, sh_y = (0.13 * W, nb + 0.11 * H) if torso_rgb is not None else (0, 0)
    if torso_rgb is not None:
        top_y = nb - 0.015 * H                          # il busto parte sotto il collo, dietro la dissolvenza
        pts = []
        for u in np.linspace(0, 1, 40):                 # collo -> spalla: prima ripida, poi in discesa lenta
            # trapezio: dal collo scende in diagonale verso la spalla (prima era una cupola tonda = "le tette")
            pts.append((W / 2 - (half_neck + u * (0.62 * W - half_neck)), top_y + (u ** 1.15) * (sh_y - top_y)))
        left = pts + [(-0.1 * W, H + 5)]
        right = [(W - px, py) for px, py in reversed(pts)]
        poly = np.array(left[::-1][::-1] + [(W + 0.1 * W, H + 5)] + right, dtype=np.float32)
        mask = np.zeros((H, W), np.float32)
        cv2.fillPoly(mask, [poly.astype(np.int32)], 1.0)
        mask = cv2.GaussianBlur(mask, (0, 0), 2.5)
        col = np.array(torso_rgb[::-1], np.float32)     # RGB -> BGR
        yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        shade = 1.0 - 0.28 * np.clip((yy - nb / H) / 0.35, 0, 1)         # piu' scuro verso il basso
        tex = cv2.GaussianBlur(np.random.RandomState(1).normal(0, 4, (H, W)).astype(np.float32), (0, 0), 1.2)[:, :, None]
        torso = np.clip(col[None, None, :] * shade + tex, 0, 255)
        canvas = canvas * (1 - mask[:, :, None]) + torso * mask[:, :, None]
    X0, Y0, X1, Y1 = max(0, x), max(0, y), min(W, x + hwid), min(H, y + hh)
    sub = head[Y0 - y:Y1 - y, X0 - x:X1 - x].astype(np.float32)
    sa = hal[Y0 - y:Y1 - y, X0 - x:X1 - x][:, :, None]
    canvas[Y0:Y1, X0:X1] = sub * sa + canvas[Y0:Y1, X0:X1] * (1 - sa)
    cv2.imwrite(out, canvas.astype(np.uint8))
    print("paste", out)


if __name__ == "__main__":
    if sys.argv[1] == "cutout":
        cutout(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "subject":
        subject(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "add":
        add(sys.argv[2], sys.argv[3], sys.argv[4], *(float(x) for x in sys.argv[5:6]))
    elif sys.argv[1] == "paste":
        rgb = None if len(sys.argv) > 5 and sys.argv[5] == "none" else (tuple(int(c) for c in sys.argv[5].split(",")) if len(sys.argv) > 5 else (40, 40, 50))
        paste(sys.argv[2], sys.argv[3], sys.argv[4], rgb, sys.argv[6] if len(sys.argv) > 6 else "video")
