#!/usr/bin/env python3
"""Le Lobby SPORT — montage d'UNE action en edit 9:16 (~9-11 s), 100 % ffmpeg, DA SPORT.

Recette générale (tirée des reels d'inspi des Spurs, voir nba/analyse-reels-inspi-et-architecture.md) :
  1. DIRECT    : le plan en direct de l'action, en couleur, jusqu'à ~1,5 s après l'impact (jamais au-delà de la coupe)
  2. FLASH     : flash blanc
  3. REPLAY    : ralenti interpolé x0,5 en N&B contrasté + grain + zoom, centré sur l'impact (~1,5 s de source -> ~3 s)
                 (vrai replay sous un autre angle s'il y en a un, sinon l'impact du direct)
  4. FLASH
  5. RÉACTION  : gros plan du joueur / célébration en couleur (ou plan qui suit le direct)
Variantes par type : contre = arrêt sur image au contact ; trois_points = replay en couleur ; crossover = ralenti plus court.

Timing : l'impact, les bornes du direct, le replay et la position de l'action viennent de analyse.affiner (Gemini lit
un compteur incrusté sur l'extrait, à 6 i/s). Les coupes de plan détectées ici bornent le direct.
Mise en page : source 16:9 -> bandeau titre 470 px en haut (DA Lobby) + vidéo 4:5 (1080x1350) dessous, recadrée
               sur l'action (positions « centre » lissées) ; source verticale -> plein écran, titre sur fond dégradé.

  montage.py <source.mp4> <action.json> <sortie.mp4>
"""
import json, os, re, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

W, H = 1080, 1920
FONT = f"{C.ROOT}/scripts/fonts/Unbounded-ExtraBold.ttf"
BANDE_H, VID_Y, VID_H = 470, 470, 1350            # 470 + 1350 = 1820 : il ne reste qu'une fine bande noire en bas
SLOW_AVANT, SLOW_APRES = 0.9, 0.6                 # ralenti : secondes de source avant/après l'impact (x0,5 -> ~3 s)
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-an"]
BW = "hue=s=0,eq=contrast=1.35:brightness=-0.03,noise=alls=12:allf=t"


def run(args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-1500:])


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", path], capture_output=True, text=True).stdout
    s = json.loads(out)["streams"][0]; n, d = s["r_frame_rate"].split("/")
    return s["width"], s["height"], float(n) / float(d)


# ---------- timing ----------
def coupes(src, a, b):
    """Instants des changements de plan entre a et b (ffmpeg scdet : gratuit et fiable sur un résumé TV)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", src, "-an",
                        "-vf", "scale=320:-2,scdet=threshold=12", "-f", "null", "-"], capture_output=True, text=True)
    return [a + float(t) for t in re.findall(r"lavfi\.scd\.time: ([\d.]+)", r.stderr)]


def R(nom, defaut):
    """Réglage chiffré appris (memoire/reglages.json, modifié par le juge Claude)."""
    return C.reglages().get(nom, defaut)


def plan_direct(src, action):
    """Direct = plan qui contient l'impact, de max(début du plan, impact - 4 s) à min(coupe suivante, impact + 1,5 s).
    Bornes imposées par le juge (V2) : action["direct_force"] = [debut, fin]."""
    imp = action["impact"]
    cs = coupes(src, max(0, imp - 8), imp + 8)
    if action.get("direct_force"):
        d, f = action["direct_force"]; return max(0.0, d), f, cs
    av_max, ap = R("direct_avant_max_s", 4.0), R("direct_apres_s", 1.5)
    avant = [c for c in cs if c <= imp - 0.3]; apres = [c for c in cs if c > imp + 0.2]
    d = max(avant[-1] + 0.05 if avant else imp - av_max, imp - av_max)
    f = min(apres[0] - 0.05 if apres else imp + ap, imp + ap)
    if imp - d < 1.5: d = imp - 1.5                        # toujours de quoi voir l'action se lancer
    if f - imp < 0.4: f = imp + 0.4
    return max(0.0, d), f, cs


# ---------- titre (DA : Unbounded ExtraBold, blanc, 1 mot surligné vert menthe, texte noir dans le surlignage) ----------
# ---------- titre (DA : Unbounded ExtraBold, blanc, 1 mot surligné vert menthe, texte noir dans le surlignage) ----------
def lignes(mots, font, largeur):
    out, cur = [], []
    for m in mots:
        essai = cur + [m]
        if cur and font.getlength(" ".join(w for w, _ in essai)) > largeur: out.append(cur); cur = [m]
        else: cur = essai
    return out + ([cur] if cur else [])


def image_titre(titre, mot, hauteur, fond=True, path=None):
    da = C.cfg()["da"]; img = Image.new("RGBA", (W, hauteur), da["fond"] if fond else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cibles = {w.strip(".,!?«»").upper() for w in (mot or "").split()}
    mots = [(w, w.strip(".,!?«»").upper() in cibles) for w in titre.upper().split()]
    for taille in (92, 84, 76, 68, 60, 54, 48, 42):
        font = ImageFont.truetype(FONT, taille); ls = lignes(mots, font, W - 140)
        larg = max(font.getlength(" ".join(w for w, _ in l)) for l in ls)      # aucun mot ne doit dépasser
        if len(ls) * taille * 1.1 < hauteur - 150 and larg <= W - 140: break
    pas = int(taille * 1.1); y = (hauteur - len(ls) * pas) // 2 + (10 if fond else -20)
    esp = font.getlength(" "); bb = font.getbbox("A")        # haut/bas réels des capitales
    for ligne in ls:
        groupes = []                                          # mots consécutifs de même état -> un seul bloc
        for w, hl in ligne:
            if groupes and groupes[-1][1] == hl: groupes[-1][0].append(w)
            else: groupes.append(([w], hl))
        x = 70
        for ws, hl in groupes:
            txt = " ".join(ws); lw = font.getlength(txt)
            if hl:
                if x > 70: x += 14
                d.rounded_rectangle([x - 14, y + bb[1] - 10, x + lw + 14, y + bb[3] + 10], radius=10, fill=da["accent"])
                d.text((x, y), txt, font=font, fill="#000000")
                x += 14
            else:
                d.text((x, y), txt, font=font, fill=da["texte"], stroke_width=0 if fond else 5, stroke_fill="#000000")
            x += lw + esp
        y += pas
    if path: img.save(path)
    return img




# ---------- recettes ----------
def plan(action, d0, f0, cs):
    """Options du juge (V2) dans action["options"] : ralenti, ralenti_nb, arret_image, reaction (booléens)."""
    t, imp = action["type"], action["impact"]
    o = action.get("options") or {}
    segs = [("direct", d0, f0, {})]
    bw = o.get("ralenti_nb", R("ralenti_nb", True) and t != "trois_points")
    sa, sp = R("ralenti_avant_s", SLOW_AVANT), R("ralenti_apres_s", SLOW_APRES)
    av, ap = {"crossover": (sa * 0.67, sp * 0.67), "trois_points": (sa * 0.55, sp * 1.5)}.get(t, (sa, sp))
    rp = action.get("replay")                              # [debut, fin, impact] d'un vrai replay (autre angle)
    if o.get("ralenti", True):
        if rp: segs.append(("replay", max(rp[0], rp[2] - av), min(rp[1], rp[2] + ap), {"bw": bw, "zoom": True}))
        else: segs.append(("replay", imp - av, imp + ap, {"bw": bw, "zoom": True}))
    if o.get("arret_image", t == "contre"): segs.insert(2 if len(segs) > 1 else 1, ("freeze", imp, imp, {}))
    rmax = R("reaction_max_s", 2.0)
    if o.get("reaction", True) and rmax > 0:
        r = action.get("reaction")
        if r: segs.append(("reaction", r[0], min(r[1], r[0] + rmax), {}))
        else:                                              # plan qui suit le direct (souvent le gros plan du marqueur)
            nxt = [c for c in cs if c > f0 + 0.02]
            a = nxt[0] + 0.1 if nxt and nxt[0] < f0 + 4 else f0
            segs.append(("reaction", a, a + min(1.8, rmax), {}))
    return segs


# ---------- cadrage ----------
def lisse(pts, fen=1.2):
    """Moyenne glissante (fenêtre en s) des positions x : la caméra virtuelle ne tremble pas."""
    return [(t, sum(v) / len(v)) for t, _ in pts for v in [[x for u, x in pts if abs(u - t) <= fen / 2]]]


def expr_x(pts, t0):
    """Expression ffmpeg x(t) linéaire par morceaux ; t du filtre = 0 au temps source t0."""
    e = f"{pts[-1][1]:.3f}"
    for (ta, xa), (tb, xb) in reversed(list(zip(pts, pts[1:]))):
        ta, tb = ta - t0, tb - t0
        e = f"if(lt(t\\,{tb:.2f})\\,{xa:.3f}+({xb - xa:.3f})*(t-{ta:.2f})/{max(0.01, tb - ta):.2f}\\,{e})"
    return f"if(lt(t\\,{pts[0][0] - t0:.2f})\\,{pts[0][1]:.3f}\\,{e})"


def cadre(sw, sh, centre, a, b):
    """Filtre qui met la source au format de la zone vidéo. À placer AVANT tout ralenti (t = temps source - a)."""
    if sw > sh:   # 16:9 -> 4:5 qui suit l'action
        pts = [p for p in (centre or []) if a - 1 <= p[0] <= b + 1]
        cx = expr_x(lisse(pts), a) if len(pts) >= 2 else "0.5"
        return (f"crop=w=ih*4/5:h=ih:x=clip(({cx})*iw-ih*2/5\\,0\\,iw-ih*4/5):y=0,"
                f"scale={W}:{VID_H}:flags=lanczos,setsar=1"), (W, VID_H)
    return f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1", (W, H)


def rendre_seg(src, kind, a, b, opt, fcadre, size, out, fps=30):
    zw, zh = size
    flash = "fade=t=in:st=0:d=0.16:color=white" if kind != "direct" else "null"
    if kind == "direct":
        run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-vf", f"{fcadre},fps={fps}", *ENC, out])
    elif kind == "replay":
        zmax = R("zoom_ralenti_max", 1.18)
        zoom = (f",zoompan=z='min(1+0.003*on,{zmax})':x='iw/2-(iw/zoom/2)':y='ih*0.45-(ih/zoom/2)':d=1:s={zw}x{zh}:fps={fps}"
                if opt.get("zoom") else "")
        vf = (f"{fcadre},setpts=2.0*PTS,minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
              f"{zoom},{BW if opt.get('bw') else 'eq=contrast=1.12:saturation=1.2'},{flash}")
        run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-vf", vf, *ENC, out])
    elif kind == "freeze":   # arrêt sur image 0,45 s, N&B, zoom rapide
        run(["-ss", f"{a:.3f}", "-i", src, "-frames:v", "1", "-vf", fcadre, out + ".png"])
        vf = (f"{BW},zoompan=z='1.12+0.006*on':x='iw/2-(iw/zoom/2)':y='ih*0.45-(ih/zoom/2)':d=1:s={zw}x{zh}:fps={fps},"
              f"fade=t=in:st=0:d=0.08:color=white")
        run(["-loop", "1", "-framerate", str(fps), "-t", "0.45", "-i", out + ".png", "-vf", vf, *ENC, out])
    else:   # réaction couleur
        vf = f"{fcadre},fps={fps},eq=contrast=1.08:saturation=1.15,{flash}"
        run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-vf", vf, *ENC, out])


def monter(src, action, out, titre=None, mot=None):
    sw, sh, _ = probe(src)
    d0, f0, cs = plan_direct(src, action)
    segs = plan(action, d0, f0, cs)
    tmp = tempfile.mkdtemp(prefix="sport_"); parts = []
    for i, (kind, a, b, opt) in enumerate(segs):
        fcadre, size = cadre(sw, sh, action.get("centre"), a, b)
        f = f"{tmp}/{i:02d}_{kind}.mp4"; rendre_seg(src, kind, a, b, opt, fcadre, size, f); parts.append(f)
    with open(f"{tmp}/l.txt", "w") as fh: fh.writelines(f"file '{x}'\n" for x in parts)
    run(["-f", "concat", "-safe", "0", "-i", f"{tmp}/l.txt", "-c", "copy", f"{tmp}/v.mp4"])
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f"{tmp}/v.mp4"],
                               capture_output=True, text=True).stdout)
    titre = titre or action.get("titre", ""); mot = mot or action.get("mot", "")
    bande = sw > sh
    image_titre(titre, mot, BANDE_H if bande else 620, fond=bande, path=f"{tmp}/titre.png")
    fond = C.cfg()["da"]["fond"].replace("#", "0x")
    if bande:
        fc = (f"color=c={fond}:s={W}x{H}:r=30:d={dur:.3f}[bg];[bg][0:v]overlay=0:{VID_Y}[a];[a][1:v]overlay=0:0,format=yuv420p[v]")
    else:
        fc = (f"[0:v]drawbox=x=0:y=0:w={W}:h=640:color=black@0.55:t=fill[a];[a][1:v]overlay=0:0,format=yuv420p[v]")
    # son : ambiance de l'action en continu (public), fondu en sortie
    fc += f";[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={max(0, dur - 0.7):.3f}:d=0.7[au]"
    run(["-i", f"{tmp}/v.mp4", "-i", f"{tmp}/titre.png", "-ss", f"{d0:.3f}", "-i", src, "-filter_complex", fc,
         "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-maxrate", "10M",
         "-bufsize", "20M", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{dur:.3f}", out])
    # couverture : image de l'impact (fin du direct) + titre
    cover = out.replace(".mp4", "_cover.jpg")
    run(["-ss", f"{min(dur - 0.1, max(0.1, action['impact'] - d0)):.2f}", "-i", out, "-frames:v", "1", "-q:v", "3", cover])
    return {"duree": round(dur, 2), "impact": round(action["impact"], 2), "direct": [round(d0, 2), round(f0, 2)],
            "segments": [[k, round(a, 2), round(b, 2)] for k, a, b, _ in segs], "format": "bande" if bande else "plein"}


if __name__ == "__main__":
    act = json.load(open(sys.argv[2]))
    print(json.dumps(monter(sys.argv[1], act, sys.argv[3]), ensure_ascii=False))
