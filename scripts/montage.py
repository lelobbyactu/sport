#!/usr/bin/env python3
"""Le Lobby SPORT — montage d'UNE action en edit 9:16 (~10-15 s), 100 % ffmpeg, DA SPORT.

Recette générale (tirée des reels d'inspi des Spurs, voir nba/analyse-reels-inspi-et-architecture.md) :
  1. DIRECT    : l'action en couleur, vitesse normale, jusqu'à ~1 s après l'impact
  2. FLASH     : flash blanc
  3. REPLAY    : ralenti interpolé ×0,5 en N&B contrasté + grain + zoom lent vers l'impact
                 (vrais replays de la vidéo s'il y en a, sinon l'impact du direct)
  4. FLASH
  5. RÉACTION  : gros plan du joueur / célébration en couleur (ou fin du direct)
Variantes par type : contre = arrêt sur image au contact ; trois_points = replay en couleur, zoom plus doux ;
crossover = ralenti plus court.

Mise en page : source 16:9 -> bandeau titre en haut (DA Lobby) + vidéo recadrée 4:3 dessous ;
               source verticale -> plein écran, titre en haut sur fond noir dégradé.

  montage.py <source.mp4> <action.json> <sortie.mp4>
"""
import json, os, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

W, H = 1080, 1920
FONT = f"{C.ROOT}/scripts/fonts/Unbounded-ExtraBold.ttf"
BANDE_H, VID_Y, VID_H = 560, 560, 810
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


def pic_audio(src, debut, fin):
    """Instant du pic de bruit (public) entre debut et fin : affine l'impact donné par Gemini (précis à ~1 s)."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(debut), "-t", str(fin - debut), "-i", src, "-vn", "-ac", "1",
                        "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(p, np.int16).astype(np.float32)
    if len(a) < 1600: return None
    rms = np.sqrt(np.convolve(a ** 2, np.ones(800) / 800, "valid"))[::400]
    return debut + float(np.argmax(rms)) * 0.05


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
def plan(action, src_fps):
    t, imp = action["type"], action["impact"]
    d0 = max(action["debut"], imp - 4.0)
    segs = [("direct", d0, min(action["fin"], imp + 1.0), {})]
    replays = action.get("replays") or []
    slow = {"crossover": 1.6, "trois_points": 2.2}.get(t, 2.6)            # durée source du ralenti (s)
    if replays:
        for i, (a, b) in enumerate(replays[:2]):
            mid = (a + b) / 2; s = max(a, mid - slow / 2)
            segs.append(("replay", s, min(b, s + slow), {"bw": t != "trois_points", "zoom": i == 0}))
    else:
        segs.append(("replay", imp - slow * 0.6, imp + slow * 0.4, {"bw": t != "trois_points", "zoom": True}))
    if t == "contre":
        segs.insert(2, ("freeze", imp, imp, {}))
    r = action.get("reaction")
    if r: segs.append(("reaction", r[0], min(r[1], r[0] + 2.2), {}))
    else: segs.append(("reaction", imp + 1.0, imp + 3.0, {}))
    return segs


def cadre(sw, sh):
    """Filtre qui met la source au format de la zone vidéo."""
    if sw > sh:   # 16:9 -> zone 1080x810 (recadrage centré 4:3)
        return f"crop=ih*4/3:ih,scale={W}:{VID_H}:flags=lanczos,setsar=1", (W, VID_H)
    return f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1", (W, H)


def rendre_seg(src, kind, a, b, opt, fcadre, size, out, fps=30):
    zw, zh = size
    flash = "fade=t=in:st=0:d=0.16:color=white" if kind != "direct" else "null"
    if kind == "direct":
        vf = f"{fcadre},fps={fps}"
        run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-vf", vf, *ENC, out])
    elif kind == "replay":
        zoom = (f",zoompan=z='min(1+0.004*on,1.28)':x='iw/2-(iw/zoom/2)':y='ih*0.45-(ih/zoom/2)':d=1:s={zw}x{zh}:fps={fps}"
                if opt.get("zoom") else "")
        vf = (f"setpts=2.0*PTS,minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
              f"{fcadre}{zoom},{BW if opt.get('bw') else 'eq=contrast=1.12:saturation=1.2'},{flash}")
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
    sw, sh, sfps = probe(src)
    p = pic_audio(src, action["impact"] - 1.2, action["impact"] + 1.2)
    if p is not None: action = {**action, "impact_gemini": action["impact"], "impact": p}
    fcadre, size = cadre(sw, sh)
    tmp = tempfile.mkdtemp(prefix="sport_"); parts = []
    for i, (kind, a, b, opt) in enumerate(plan(action, sfps)):
        f = f"{tmp}/{i:02d}_{kind}.mp4"; rendre_seg(src, kind, a, b, opt, fcadre, size, f); parts.append(f)
    with open(f"{tmp}/l.txt", "w") as fh: fh.writelines(f"file '{x}'\n" for x in parts)
    run(["-f", "concat", "-safe", "0", "-i", f"{tmp}/l.txt", "-c", "copy", f"{tmp}/v.mp4"])
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f"{tmp}/v.mp4"],
                               capture_output=True, text=True).stdout)
    titre = titre or action.get("titre", ""); mot = mot or action.get("mot", "")
    bande = sw > sh
    image_titre(titre, mot, BANDE_H if bande else 620, fond=bande, path=f"{tmp}/titre.png")
    fond = C.cfg()["da"]["fond"].replace("#", "0x")
    a0 = max(action["debut"], action["impact"] - 4.0)
    if bande:
        fc = (f"color=c={fond}:s={W}x{H}:r=30:d={dur:.3f}[bg];[bg][0:v]overlay=0:{VID_Y}[a];[a][1:v]overlay=0:0,format=yuv420p[v]")
    else:
        fc = (f"[0:v]drawbox=x=0:y=0:w={W}:h=640:color=black@0.55:t=fill[a];[a][1:v]overlay=0:0,format=yuv420p[v]")
    # son : ambiance de l'action en continu (public), fondu en sortie
    fc += f";[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={max(0, dur - 0.7):.3f}:d=0.7[au]"
    run(["-i", f"{tmp}/v.mp4", "-i", f"{tmp}/titre.png", "-ss", f"{a0:.3f}", "-i", src, "-filter_complex", fc,
         "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-maxrate", "10M",
         "-bufsize", "20M", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{dur:.3f}", out])
    # couverture : image de l'impact + titre
    cover = out.replace(".mp4", "_cover.jpg")
    run(["-ss", f"{min(dur - 0.1, max(0.1, action['impact'] - a0)):.2f}", "-i", out, "-frames:v", "1", "-q:v", "3", cover])
    return {"duree": round(dur, 2), "impact_affine": round(action["impact"], 2), "segments": len(parts), "format": "bande" if bande else "plein"}


if __name__ == "__main__":
    act = json.load(open(sys.argv[2]))
    print(json.dumps(monter(sys.argv[1], act, sys.argv[3]), ensure_ascii=False))
