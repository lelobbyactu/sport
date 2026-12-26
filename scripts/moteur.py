#!/usr/bin/env python3
"""Le Lobby SPORT — moteur du monteur Claude : un plan de montage JSON -> la vidéo finie (procédure : docs/monteur-claude.md).

Reprend la recette du n°4 Riner validée par Alix le 24/12 : plein écran 9:16 qui suit l'athlète, phrases du commentateur à l'écran,
lente poussée dans chaque plan, zooms légers, fondus de 0,15 s, son d'origine. Aucun appel Gemini, aucun réseau.

  moteur.py regarder <src> <début> <fin> <sortie.jpg> [pas]   -> planche datée avec une règle 0 à 1 (pour lire les x)
  moteur.py verifier <plan.json> <src>                        -> erreurs du plan, sans rendu
  moteur.py monter <plan.json> <src> <sortie.mp4>             -> vidéo + _cover.jpg + _planche.jpg

Plan (tous les temps en secondes de la SOURCE) :
{"rang": 6, "titre": ["l1", "l2", "l3"], "hl": 1,
 "sequences": [{"debut": 39.5, "fin": 68.0, "cadre": "plein",            "plein" (9:16), "moyen" (4:5) ou "entier" (tout le plan)
                "x": [[39.5, 0.55], [40.3, 0.73]],                       centre de l'action, 0 = bord gauche de l'image source
                "y": 0.45, "serre": 1.0}],                               facultatifs : hauteur du cadre, zoom fixe de 1 à 1,6
 "zooms": [[45.2, 48.6, 0.10]],                                          facultatif : [début, fin, force 0 à 0,15]
 "textes": [{"debut": 45.4, "fin": 46.5, "texte": "OUI !", "vert": "OUI", "grand": true}]}      « | » = retour à la ligne
"""
import json, os, subprocess, sys, tempfile
from functools import lru_cache
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bestof as B, cadrage, controle, montage as M, top50
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
CADRES = {"plein": (1080, 1920, 0), "moyen": (1080, 1350, 400), "entier": (1080, 608, 656)}     # largeur, hauteur, y
DMIN, DMAX, Y_TEXTE, MARGE = 38.0, 72.0, 1390, 900


# ---------- contrôle du plan ----------
def verifier(p, duree_src):
    """Liste des erreurs qui rendraient la vidéo mauvaise ou illisible."""
    e = []; total = 0.0; seqs = p.get("sequences") or []
    if len(p.get("titre") or []) != 3: e.append("titre : il faut 3 lignes")
    if not seqs: return e + ["aucune séquence"]
    for i, s in enumerate(seqs):
        a, b = float(s["debut"]), float(s["fin"]); total += b - a
        if not 0 <= a < b <= duree_src + 0.05: e.append(f"séquence {i} : bornes {a}-{b} hors de la source ({duree_src:.1f} s)"); continue
        if b - a < 3: e.append(f"séquence {i} : {b - a:.1f} s, trop court (5 s minimum par action)")
        if s.get("cadre", "plein") not in CADRES: e.append(f"séquence {i} : cadre inconnu")
        if not s.get("x"): e.append(f"séquence {i} : pas de points x")
        elif any(not 0 <= x <= 1 for _, x in s["x"]): e.append(f"séquence {i} : x hors de 0 à 1")
    total -= B.FONDU * (len(seqs) - 1)
    if not DMIN <= total <= DMAX: e.append(f"durée totale {total:.1f} s, attendu {DMIN:.0f} à {DMAX:.0f}")
    dedans = lambda t: any(s["debut"] - 0.05 <= t <= s["fin"] + 0.05 for s in seqs)
    ts = sorted(p.get("textes") or [], key=lambda t: t["debut"])
    for t in ts:
        if not (dedans(t["debut"]) and dedans(t["fin"])): e.append(f"texte « {t['texte']} » hors des séquences")
        if t["fin"] - t["debut"] < 0.5: e.append(f"texte « {t['texte']} » affiché moins de 0,5 s")
        if len(t["texte"].split("|")) > 3: e.append(f"texte « {t['texte']} » : 3 lignes au plus")
    e += [f"textes qui se chevauchent à {v['debut']} s" for u, v in zip(ts, ts[1:]) if v["debut"] < u["fin"] - 0.01]
    return e


# ---------- cadre ----------
def plans(src, s):
    """Plans de la séquence (entre deux coupes de la source) : [(début, fin, [(t, x)])]. Le cadre saute net d'un plan à l'autre."""
    a, b = s["debut"], s["fin"]; pts = sorted((float(t), float(x)) for t, x in s["x"])
    bornes = [a, *[c for c in sorted(M.coupes(src, a, b)) if a + 0.1 < c < b - 0.1], b]; out = []; dernier = pts[0][1]
    for u, v in zip(bornes, bornes[1:]):
        ici = [p for p in pts if u - 0.04 <= p[0] < v - 0.04] or [(u, float(np.interp(u, *zip(*pts))) if len(pts) > 1 else dernier)]
        out.append((u, v, ici)); dernier = ici[-1][1]
    return out


def ou(pl, t):
    u, v, k = next((p for p in reversed(pl) if t >= p[0] - 1e-3), pl[0]); ts, xs = zip(*k)
    return float(np.mean([np.interp(t + o, ts, xs) for o in np.linspace(-0.25, 0.25, 9)])), u, v


def zoom(t, u, v, zs):
    z = 1 + 0.045 * min(1.0, (t - u) / max(1.5, v - u))                  # lente poussée dans chaque plan
    for a, b, f in zs:
        if a <= t < b: d = t - a; z += min(0.15, f) * (min(1.0, d / 0.22) if d < 1.4 else max(0.0, 1 - (d - 1.4) / 1.2))
    return z


# ---------- textes ----------
@lru_cache(None)
def bloc_texte(texte, vert, grand):
    taille = 84 if grand else 58; l = texte.upper().split("|")
    if len(l) == 1 and len(texte) > 15 and " " in texte:                 # deux lignes équilibrées
        m = l[0].split(" "); k = min(range(1, len(m)), key=lambda i: abs(len(" ".join(m[:i])) - len(" ".join(m[i:]))))
        l = [" ".join(m[:k]), " ".join(m[k:])]
    f = lambda s: ImageFont.truetype(top50.FONT, s)
    while max(f(taille).getlength(x) for x in l) > MARGE and taille > 30: taille -= 2
    ft = f(taille); pas = int(taille * 1.3); net = lambda m: m.strip(",;:.!?…«»\"'’"); verts = {net(m) for m in vert.upper().split()}
    im = Image.new("RGBA", (W, pas * len(l) + 60), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for j, x in enumerate(l):
        cx = (W - ft.getlength(x)) / 2
        for m in x.split(" "):
            d.text((cx, 20 + j * pas), m, font=ft, fill=top50.G if net(m) and net(m) in verts else top50.WH, stroke_width=8, stroke_fill=top50.N)
            cx += ft.getlength(m + " ")
    return im


def poser(im, l, cx, cy):
    """Colle l centré en (cx, cy), même s'il dépasse de l'image."""
    x, y = int(cx - l.width / 2), int(cy - l.height / 2); g, h = max(0, -x), max(0, -y)
    c = l.crop((g, h, min(l.width, W - x), min(l.height, H - y)))
    if c.width > 0 and c.height > 0: im.alpha_composite(c, (max(0, x), max(0, y)))


def poser_titre(im, bloc, hb, t):
    """Titre 2,5 s, puis « pop » (gonfle de 6 % et se rétracte en s'effaçant)."""
    u, sc, al = t - top50.POP_T, 1.0, 1.0
    if u >= 0.3: return
    if u >= 0.15: k = (u - 0.15) / 0.15; sc, al = 1.06 * (1 - k), 1 - k
    elif u >= 0: sc = 1 + 0.06 * u / 0.15
    if sc < 0.03: return
    l = bloc if sc == 1 else bloc.resize((max(1, int(W * sc)), max(1, int(700 * sc))), Image.BILINEAR)
    if al < 1: l = l.copy(); l.putalpha(l.getchannel("A").point(lambda v: int(v * al)))
    cy = 120 + hb / 2; poser(im, l, W / 2, 960 + cy + (350 - cy) * sc)


# ---------- rendu ----------
def rendre(job):
    src, p, i, fps, sortie, tmp = job; s = p["sequences"][i]; a, b = float(s["debut"]), float(s["fin"]); n = int(round((b - a) * fps))
    w, h, _ = M.probe(src); g, dr, ht, bs = cadrage.bandes(cadrage._images(src, a, b))       # bandes noires d'une vieille image 4:3
    L, R, T, D = w * g, w * (1 - dr), h * ht, h * (1 - bs); pl = plans(src, s); serre = min(1.6, max(1.0, float(s.get("serre", 1))))
    vw, vh, vy = CADRES[s.get("cadre", "plein")]; textes = [(t["debut"], t["fin"], bloc_texte(t["texte"], t.get("vert", ""), bool(t.get("grand"))))
                                                            for t in p.get("textes") or []]
    base = f"{tmp}/base{i}.png"; top50.base_png(p["rang"], base); base = Image.open(base).convert("RGBA"); bb = base.getbbox(); base = base.crop(bb)
    bas = Image.new("L", (1, 700), 0)
    for y in range(700): bas.putpixel((0, y), int(120 * min(1, y / 450)))
    voile = Image.new("RGBA", (W, 700)); voile.putalpha(bas.resize((W, 700)))
    bloc, hb = top50.bloc_titre(p["titre"], p.get("hl", 1))
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-i", src, "-an", "-vf",
                            f"yadif=mode=send_frame:deint=interlaced,fps={fps},{B.GRADE}", "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                            "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-map", "0:v", "-map", "1:a:0", "-af", "apad", "-t", f"{n / fps:.3f}",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                            "-ar", "48000", "-ac", "2", sortie], stdin=subprocess.PIPE)
    brut = None
    for k in range(n):
        r = dec.stdout.read(w * h * 3)
        if len(r) == w * h * 3: brut = r
        if brut is None: raise RuntimeError(f"séquence {i} : image illisible à {a} s")
        t = a + k / fps; im = Image.frombuffer("RGB", (w, h), brut, "raw", "RGB", 0, 1); cx, u, v = ou(pl, t); z = serre * zoom(t, u, v, p.get("zooms") or [])
        ch = min(D - T, (R - L) * vh / vw) / z; cw = ch * vw / vh
        x0 = min(R - cw, max(L, cx * w - cw / 2)); y0 = T + (D - T - ch) * float(s.get("y", 0.45))
        net = im.resize((vw, vh), Image.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch)).filter(ImageFilter.UnsharpMask(1.6, 55, 2))
        if vh < H:                                                       # 4:5 ou plan entier : autour, l'image floutée
            fh = D - T; fw = min(R - L, fh * 9 / 16); fx = min(R - fw, max(L, cx * w - fw / 2))
            f = im.resize((135, 240), Image.BILINEAR, box=(fx, T, fx + fw, T + fh)).filter(ImageFilter.GaussianBlur(7)).point(lambda c: int(c * 0.72))
            f = f.resize((W, H), Image.BICUBIC); f.paste(net, (0, vy)); net = f
        im = net.convert("RGBA"); im.alpha_composite(voile, (0, H - 700)); im.alpha_composite(base, bb[:2])
        if i == 0 and k / fps < 2.8: poser_titre(im, bloc, hb, k / fps)
        for d, e, l in textes:
            if d <= t < e:
                sc = 1 + 0.18 * max(0, 1 - (t - d) / 0.14)
                poser(im, l if sc == 1 else l.resize((int(l.width * sc), int(l.height * sc)), Image.BILINEAR), W / 2, Y_TEXTE); break
        enc.stdin.write(im.convert("RGB").tobytes())
    enc.stdin.close(); dec.stdout.close(); dec.wait()
    if enc.wait(): raise RuntimeError(f"séquence {i} : encodage raté")
    return sortie


def cadence(src):
    """Images par seconde de la source (moitié au-delà de 31) : pas de saccade de conversion."""
    f = M.probe(src)[2]; f = f / 2 if f > 31 else f
    return round(f, 3) if f >= 20 else 25


def monter(p, src, out):
    e = verifier(p, B.duree(src))
    if e: raise SystemExit("Plan refusé :\n- " + "\n- ".join(e))
    with tempfile.TemporaryDirectory(prefix="moteur_") as tmp:
        fps = cadence(src); n = len(p["sequences"])
        with Pool(min(n, os.cpu_count() or 2)) as pool:
            clips = pool.map(rendre, [(src, p, i, fps, f"{tmp}/{i:02d}.mp4", tmp) for i in range(n)], chunksize=1)
        durees = [B.duree(c) for c in clips]; fc, pv, pa, off, departs = [], "[0:v]", "[0:a]", 0.0, [0.0]
        for i in range(1, n):
            off += durees[i - 1] - B.FONDU; departs.append(off)
            fc += [f"{pv}[{i}:v]xfade=transition=fade:duration={B.FONDU}:offset={off:.3f}[v{i}]", f"{pa}[{i}:a]acrossfade=d={B.FONDU}:c1=tri:c2=tri[a{i}]"]
            pv, pa = f"[v{i}]", f"[a{i}]"
        total = off + durees[-1]
        fc += [f"{pv}format=yuv420p[v]", f"{pa}loudnorm=I=-14:TP=-1.2:LRA=11,afade=t=out:st={max(0, total - 0.6):.2f}:d=0.6[a]"]
        B.run([*sum((["-i", c] for c in clips), []), "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
               "-crf", "20", "-maxrate", "8M", "-bufsize", "16M", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", out])
    racine = out[:-4]; B.run(["-ss", "4", "-i", out, "-frames:v", "1", "-q:v", "3", f"{racine}_cover.jpg"])
    meta = {"format": "top50", "duree": round(B.duree(out), 2), "nb_actions": n, "drops": [], "monteur": "claude",
            "segments_edit": [["action", round(d, 2), round(float(s["debut"]), 2), 1.0, i] for i, (d, s) in enumerate(zip(departs, p["sequences"]))]}
    controle.planche_edit(out, meta, f"{racine}_planche.jpg", n=16); pb = controle.video_ok(out, DMIN - 1, DMAX + 1)
    if pb: raise SystemExit("Vidéo refusée : " + " ; ".join(pb))
    return meta


def regarder(src, a, b, out, pas=1.0):
    """Images de la source toutes les `pas` secondes (48 au plus), graduées de 0 à 1 en largeur : pour choisir bornes et x."""
    vig = []; f = ImageFont.truetype(top50.FONT, 12); t = a
    while t <= b and len(vig) < 48:
        im = controle.image(src, t, 400)
        if im is not None:
            d = ImageDraw.Draw(im)
            for k in range(1, 10):
                x = im.width * k / 10; d.line([x, im.height - (16 if k == 5 else 9), x, im.height], fill=top50.G, width=2)
                d.text((x - 8, im.height - 28), f".{k}", font=f, fill=top50.G, stroke_width=2, stroke_fill=top50.N)
            vig.append((im, f"src {t:.2f}"))
        t += pas
    return controle._grille(vig, 4, out)


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "regarder": print(regarder(sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5], float(sys.argv[6]) if len(sys.argv) > 6 else 1.0))
    elif c == "verifier": print("\n".join(verifier(json.load(open(sys.argv[2])), B.duree(sys.argv[3]))) or "plan OK")
    elif c == "monter": print(json.dumps(monter(json.load(open(sys.argv[2])), sys.argv[3], sys.argv[4]), ensure_ascii=False))
