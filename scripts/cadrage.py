#!/usr/bin/env python3
"""Le Lobby SPORT — choix automatique du cadrage de chaque séquence (règle d'Alix du 22/12/2026), sans IA.

Priorité C, sinon B, sinon A :
  C = plein écran 9:16 ; B = 4:5 ; A = tout le plan, zoom x1,2 sur l'action. Autour de B et A : l'image floutée (jamais de noir).
On prend le premier cadrage qui passe les deux tests :
  - netteté : l'agrandissement à partir de la définition RÉELLE de l'image (une vieille vidéo exportée en 1080p n'a souvent que
    400 lignes utiles) reste sous AGRANDI ;
  - action visible : la zone d'action donnée par Gemini (« zone » : [[t, gauche, droite], …], 0 à 1) tient dans le cadre
    pendant au moins VISIBLE du temps. Sans zone, on ne prend jamais le risque du C : B si le plan est serré, sinon A.
Le juge peut imposer un cadrage avec le champ « cadrage » ("A", "B" ou "C") d'une action.
"""
import io, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import montage as M

W, H = 1080, 1920
VIDEO = {"C": (1080, 1920, 0), "B": (1080, 1350, 400), "A": (1080, 608, 656)}      # largeur, hauteur, y dans l'image
AGRANDI = {"C": 3.1, "B": 2.0}     # agrandissement maximal accepté (C : n°3 Marchand à x3,0 jugé bien mieux que le 16:9, Alix 23/12)
VISIBLE = {"C": 0.7, "B": 0.85}    # part du temps où toute l'action doit être dans le cadre (C : quitte à ne pas tout voir)
ZOOM_A = 1.2
PERTE = 0.085                      # au-delà de 8,5 % de détail perdu en réduisant l'image, la définition était utile (calé sur 1080p, 720p, 480p, 360p)
CONSIGNE_ZONE = ('"zone" : liste de [temps, gauche, droite], une valeur par seconde du début à la fin de la séquence et une juste après chaque '
                 'changement de plan : bords gauche et droit (0 = bord gauche de l\'image, 1 = bord droit) de ce qu\'il FAUT voir pour '
                 'comprendre l\'action à cet instant (ballon, joueur qui l\'a, adversaire direct, et le but ou le cercle au moment du tir ; '
                 'sur un gros plan : le visage ou le trophée). Sois précis : ni toute l\'image par défaut, ni seulement le ballon')


def _images(src, a, b, n=6):
    out = []
    for i in range(n):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a + (b - a) * (i + 0.5) / n:.2f}", "-i", src, "-frames:v", "1",
                            "-vf", "format=gray", "-f", "image2pipe", "-vcodec", "pgm", "-"], capture_output=True)
        if r.stdout: out.append(Image.open(io.BytesIO(r.stdout)).convert("L"))
    return out


def bandes(ims):
    """Fraction noire à gauche et à droite (vieille image 4:3 dans une vidéo 16:9), en haut et en bas. (g, d, h, b)"""
    if not ims: return 0.0, 0.0, 0.0, 0.0
    m = np.max([np.asarray(i) for i in ims], axis=0)
    def bord(v):
        k = np.flatnonzero(np.percentile(v, 98, axis=1) > 32)
        return (k[0] / len(v), 1 - (k[-1] + 1) / len(v)) if len(k) else (0.0, 0.0)
    r = (*bord(m.T), *bord(m))
    return tuple(x if 0.01 < x < 0.3 else 0.0 for x in r)


def definition(ims):
    """Nombre de lignes réellement utiles : la plus petite hauteur où l'image peut être réduite sans perdre de détail. Mesuré sur les
    zones les plus nettes (un gros plan a un fond flou, ce n'est pas un défaut)."""
    def perte(im, h):
        w0, h0 = im.size; n = max(24, h0 // 12); l, c = h0 // n, w0 // n
        d = im.resize((max(1, round(w0 * h / h0)), h), Image.LANCZOS).resize((w0, h0), Image.BICUBIC)
        x, y = (np.asarray(i, np.float32)[: l * n, : c * n].reshape(l, n, c, n).transpose(0, 2, 1, 3).reshape(l * c, -1) for i in (im, d))
        s = x.std(1); k = s > 10                                     # une zone unie (pelouse, ciel) ne dit rien
        return float(np.percentile(np.sqrt(((x - y) ** 2).mean(1))[k] / s[k], 90)) if k.sum() > 5 else 0.0
    if not ims: return 0
    h0 = ims[0].size[1]; prec = None
    for k in (0.25, 0.33, 0.45, 0.55, 0.67, 0.83):
        p = float(np.median([perte(i, int(h0 * k)) for i in ims]))
        if p <= PERTE:
            return int(h0 * (k if prec is None else k - (k - prec[0]) * (PERTE - p) / max(1e-6, prec[1] - p)))
        prec = (k, p)
    return h0


def plafond_debit(src, sh):
    """Une vidéo trop compressée est pleine de blocs, que la mesure de détail prend pour du détail : 1080 lignes demandent ~3 Mb/s
    en H.264 (~2 en VP9/AV1)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name:format=bit_rate",
                        "-of", "json", src], capture_output=True, text=True).stdout
    try: j = json.loads(r); mb = float(j["format"]["bit_rate"]) / 1e6; codec = j["streams"][0]["codec_name"]
    except (KeyError, IndexError, ValueError): return sh
    return int(min(sh, 1080 * (mb / (3.0 if codec == "h264" else 2.0)) ** 0.5))


def zones(s, a, b, g=0.0, d=0.0):
    """Zones valides entre a et b, ramenées à l'image sans ses bandes noires latérales : [(t, gauche, droite)]."""
    import analyse
    out = []
    for z in s.get("zone") or []:
        try: t, x0, x1 = analyse.secondes(z[0]), float(z[1]), float(z[2])
        except Exception: continue
        x0, x1 = (min(1.0, max(0.0, (x - g) / (1 - g - d))) for x in sorted((x0, x1)))
        if a - 0.6 <= t <= b + 0.6: out.append((t, x0, x1))
    return sorted(out)


def trajectoire(pts, cs, a, b, larg):
    """Centre du cadre (t, x) : lissé dans chaque plan, avec un saut net aux changements de plan (jamais de glissement d'un plan à l'autre)."""
    out = []; bornes = [a, *[c for c in sorted(cs) if a + 0.1 < c < b - 0.1], b]
    m = larg / 2; borne = lambda x: min(1 - m, max(m, x))
    for i, (u, v) in enumerate(zip(bornes, bornes[1:])):
        ici = [p for p in pts if (i == 0 or p[0] >= u) and (v == b or p[0] < v)]
        l = [(min(max(t, u), v - 0.02), borne(x)) for t, x in M.lisse(ici, 2.0)] or [(u, 0.5)]
        out += [(u, l[0][1]), *[p for p in l if u < p[0] < v - 0.02], (v - 0.02, l[-1][1])]
    return out


def position(traj, t):
    return float(np.interp(t, [p[0] for p in traj], [p[1] for p in traj]))


def choisir(src, s, a, b):
    """Cadrage de la séquence [a, b] : {"cadrage", "definition", "raison", "crop", "traj"}."""
    sw, sh, _ = M.probe(src); ims = _images(src, a, b); g, d, h, bas = bandes(ims)
    cw, ch = sw * (1 - g - d), sh * (1 - h - bas)
    if cw <= ch: return {"cadrage": "C", "definition": sh, "raison": "source verticale", "crop": None, "traj": []}
    utiles = [i.crop((int(g * sw), int(h * sh), int((1 - d) * sw), int((1 - bas) * sh))) for i in ims]
    lignes = min(definition(utiles), plafond_debit(src, sh))
    zs = zones(s, a, b, g, d); cs = M.coupes(src, a, b); assez = len(zs) >= max(2, (b - a) / 3)
    pts = [(t, (x0 + x1) / 2) for t, x0, x1 in zs] if zs else \
          [(p[0], (p[1] - g) / (1 - g - d)) for p in s.get("centre") or [] if a - 1 <= p[0] <= b + 1]
    force = s.get("cadrage") if s.get("cadrage") in VIDEO else None; notes = []
    for nom in ("C", "B", "A"):
        vw, vh, _ = VIDEO[nom]; larg = min(1.0, ch * vw / vh / cw) if nom != "A" else 1 / ZOOM_A
        traj = trajectoire(pts, cs, a, b, larg)
        if force:
            if nom == force: notes = ["imposé par le juge"]; break
            continue
        if nom == "A": break
        agr = vh / max(1, lignes)
        if agr > AGRANDI[nom]: notes.append(f"{nom} : trop agrandi (x{agr:.1f})"); continue
        if assez:
            vu = np.mean([position(traj, t) - larg / 2 - 0.02 <= x0 and x1 <= position(traj, t) + larg / 2 + 0.02 for t, x0, x1 in zs])
            if vu < VISIBLE[nom]: notes.append(f"{nom} : action coupée ({vu:.0%} du temps visible)"); continue
        elif nom == "C" or s.get("cadre") != "serre": notes.append(f"{nom} : zone d'action inconnue"); continue
        break
    return {"cadrage": nom, "definition": lignes, "raison": " ; ".join(notes) or "net et action entière",
            "crop": [int(cw) // 2 * 2, int(ch) // 2 * 2, int(g * sw), int(h * sh)], "traj": traj}


def filtre(c, a, vitesse_pts=""):
    """Filtre complet [0:v] -> [cad] (1080x1920). a = temps source du début ; vitesse_pts = suffixe de ralenti (« ,setpts=… »)."""
    tete = "[0:v]yadif=mode=send_frame:deint=interlaced"
    if not c["crop"]:
        return f"{tete},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1{vitesse_pts}[cad]"
    vw, vh, y = VIDEO[c["cadrage"]]; cw, ch, x0, y0 = c["crop"]
    x = M.expr_x(c["traj"], a)
    if c["cadrage"] == "A": w, h = f"iw/{ZOOM_A}", f"min(ih\\,iw/{ZOOM_A}*{vh}/{vw})"
    else: w, h = f"min(iw\\,ih*{vw}/{vh})", "ih"
    net = "hqdn3d=1:1:3:3," if c["definition"] < 700 else ""
    base = (f"{tete},crop={cw}:{ch}:{x0}:{y0},{net}crop=w={w}:h={h}:x=clip(({x})*iw-ow/2\\,0\\,iw-ow):y=(ih-oh)/2,"
            f"scale={vw}:{vh}:flags=lanczos,unsharp=5:5:0.5,setsar=1{vitesse_pts}")
    if c["cadrage"] == "C": return base + "[cad]"
    return (f"{base},split[n][f];[f]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=14:2,"
            f"eq=brightness=-0.10,scale={W}:{H},setsar=1[bg];[bg][n]overlay=0:{y}[cad]")


def resume(c):
    return {k: c[k] for k in ("cadrage", "definition", "raison")}


if __name__ == "__main__":      # cadrage.py <source> <séquences.json> : affiche le choix de chaque séquence, sans rendu
    for s in json.load(open(sys.argv[2])): print(resume(choisir(sys.argv[1], s, s["debut"], s["fin"])))
