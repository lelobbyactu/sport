#!/usr/bin/env python3
"""Le Lobby SPORT — garde-fous sans IA + planches pour le juge Claude.

Garde-fous (gratuits, avant tout avis) :
  action_ok(action, duree_src)    -> None ou la raison du refus (moment hors vidéo, tableau final, bornes absurdes)
  video_ok(mp4)                   -> liste des problèmes (durée, image figée)
Planches (images que le juge Claude regarde, commitées avec le post) :
  planche_edit(mp4, meta, out)    -> 12 images de l'edit en grille, avec le temps et le segment
  planche_source(src, action, out)-> 24 images de la source autour de l'action, avec le temps d'origine (pour corriger en V2)

  controle.py planche <edit.mp4> <fiche.json> <sortie.jpg>    (test local)
"""
import json, os, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

FONT = f"{C.ROOT}/scripts/fonts/Unbounded-ExtraBold.ttf"


def duree(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def image(path, t, largeur):
    """Une image de la vidéo à l'instant t (seek rapide), en niveaux RGB, largeur donnée."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", path, "-frames:v", "1",
                        "-vf", f"scale={largeur}:-2", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    if r.returncode or not r.stdout: return None
    from io import BytesIO
    return Image.open(BytesIO(r.stdout)).convert("RGB")


# ---------- garde-fous ----------
def action_ok(a, duree_src):
    R = C.reglages(); marge = R.get("marge_fin_video_s", 25.0)
    if not (a["debut"] < a["fin"]): return "bornes de l'action incohérentes"
    if a["impact"] < 1: return "impact au tout début de la vidéo"
    if duree_src and a["impact"] > duree_src - marge:
        return f"impact à {a['impact']:.0f} s sur {duree_src:.0f} s : fin du résumé (tableau du score), pas une action"
    if duree_src and a["debut"] > duree_src: return "action après la fin de la vidéo"
    return None


def video_ok(path, dmin=None, dmax=None):
    """dmin/dmax : bornes propres au format (compil : bloc « compil » de config.json), sinon réglages du juge."""
    R = C.reglages(); d = duree(path); pb = []
    dmin = R.get("duree_min_s", 6.0) if dmin is None else dmin
    dmax = R.get("duree_max_s", 30.0) if dmax is None else dmax
    if d < dmin: pb.append(f"edit trop court ({d:.1f} s)")
    if d > dmax: pb.append(f"edit trop long ({d:.1f} s)")
    if d >= 1:   # image figée : on compare des vignettes réparties sur la vidéo (zone vidéo, sous le titre)
        ims = [image(path, d * (i + 0.5) / 8, 108) for i in range(8)]
        ims = [np.asarray(i.convert("L"), dtype=np.int16)[50:] for i in ims if i is not None]
        if len(ims) >= 4:
            diff = np.mean([np.abs(x - y).mean() for x, y in zip(ims, ims[1:]) if x.shape == y.shape] or [99])
            if diff < 2.0: pb.append(f"image quasi figée (écart moyen {diff:.1f}) : tableau, pub ou écran fixe")
    return pb


# ---------- planches ----------
def _grille(vignettes, cols, out):
    w, h = vignettes[0][0].size; rows = (len(vignettes) + cols - 1) // cols
    g = Image.new("RGB", (cols * w, rows * (h + 34)), "#111114"); d = ImageDraw.Draw(g)
    f = ImageFont.truetype(FONT, 18)
    for i, (im, label) in enumerate(vignettes):
        x, y = (i % cols) * w, (i // cols) * (h + 34)
        g.paste(im, (x, y + 34)); d.text((x + 6, y + 6), label, font=f, fill="#00FF88")
    g.save(out, quality=78)
    return out


def segments_edit(meta):
    """[(debut_edit, fin_edit, nom, debut_source, vitesse)] à partir des segments rendus par montage.monter."""
    if meta.get("segments_edit"):     # compil : [nom, debut_edit, debut_source, vitesse, n° d'action]
        se = meta["segments_edit"]; fins = [x[1] for x in se[1:]] + [meta.get("duree", se[-1][1] + 2)]
        return [(e[1], f, f"#{e[4] + 1} {e[0]}", e[2], e[3]) for e, f in zip(se, fins)]
    t, out = 0.0, []
    segs = meta.get("segments")
    for k, a, b in (segs if isinstance(segs, list) else []):
        vit = 0.5 if k == "replay" else 1.0
        dur = 0.45 if k == "freeze" else (b - a) / vit
        out.append((t, t + dur, k, a, vit)); t += dur
    return out


def planche_edit(mp4, meta, out, n=12):
    d = duree(mp4); segs = segments_edit(meta); vig = []
    for i in range(n):
        t = d * (i + 0.5) / n; im = image(mp4, t, 270)
        if im is None: continue
        s = next((s for s in segs if s[0] <= t < s[1]), None)
        src = f" · src {s[3] + (t - s[0]) * s[4]:.1f}" if s and "freeze" not in s[2] else ""
        vig.append((im, f"{t:4.1f}s {s[2] if s else ''}{src}"))
    return _grille(vig, 4, out) if vig else None


def planche_source(src, action, out, avant=8.0, apres=10.0, pas=0.75):
    imp = action["impact"]; vig = []
    t = max(0.0, imp - avant)
    while t <= imp + apres and len(vig) < 24:
        im = image(src, t, 270)
        if im is not None: vig.append((im, f"src {t:.2f}" + ("  ← impact" if abs(t - imp) < pas / 2 else "")))
        t += pas
    return _grille(vig, 6, out) if vig else None


def planche_source_compil(src, actions, out):
    """Compil : 4 images de la source par action (avant, geste, après), temps d'origine, pour corriger le plan en V2."""
    vig = []
    for n, a in enumerate(actions[:6]):
        for dt_ in (-1.5, -0.5, 0.0, 1.0):
            im = image(src, a["impact"] + dt_, 270)
            if im is not None: vig.append((im, f"#{n + 1} src {a['impact'] + dt_:.2f}" + (" ← impact" if dt_ == 0 else "")))
    return _grille(vig, 4, out) if vig else None


if __name__ == "__main__":
    if sys.argv[1] == "planche":
        meta = json.load(open(sys.argv[3])).get("montage", {})
        print(planche_edit(sys.argv[2], meta, sys.argv[4]), video_ok(sys.argv[2]))
