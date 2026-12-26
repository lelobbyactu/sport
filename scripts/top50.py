#!/usr/bin/env python3
"""Le Lobby SPORT — série « Top 50 des moments du sport FR » (format validé par Alix le 21/12/2026).

Un clip par moment, monté depuis la vidéo YouTube (commentateurs français) :
  - 40 s à 1 min 10, best-of du moment : on comprend l'action en entier (6-10 s avant le geste), commentateur gardé jusqu'au
    bout de sa phrase, la 1re séquence est prolongée de 2,5 s avant (le titre la cache pendant 2,5 s) ;
  - cadrage choisi par cadrage.py : plein écran, sinon 4:5, sinon tout le plan (fond = image floutée, plus de terrain vert) ;
  - template : bandeau haut « TOP 50 / SPORT FR » + gros numéro /50 sur un voile sombre, titre 3 lignes
    (mot clé sur cadre #00FF88) qui disparaît à 2,5 s en « pop » (gonfle 6 % puis se rétracte en s'effaçant, 0,3 s) ;
  - zone sous-titres en bas laissée libre (sous-titres plus tard) ; pas de musique, pas de flash, pas de ralenti.

  top50.py <entrée.json> <dossier_sortie>      entrée = {rang, titre:[l1,l2,l3], hl:1, moment, url}
"""
import glob, json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cadrage, citation, common as C, bestof as B
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
G, N, WH = (0, 255, 136), (17, 17, 20), (255, 255, 255)
FONT = f"{C.ROOT}/scripts/fonts/Unbounded-ExtraBold.ttf"
AVANT, DMIN, DMAX, POP_T = 2.5, 40.0, 70.0, 2.5
f = lambda s: ImageFont.truetype(FONT, s)

PROMPT = """Tu es le monteur de « Le Lobby SPORT » (compte français centré sur l'ÉMOTION du sport). Série « Top 50 des moments du sport français » : ce clip raconte « {moment} ».
La vidéo a des commentateurs français. Choisis dans cette vidéo les séquences à garder pour un montage de {dmin:.0f} à {dmax:.0f} secondes au total (vise {cible:.0f} s) :
- le moment clé EN ENTIER : on doit comprendre l'action depuis sa naissance (récupération, passe, coup franc, début de l'échange…) jusqu'au geste décisif et à la réaction immédiate, soit 8 à 20 s par séquence ; jamais seulement les 3 dernières secondes ;
- puis, si la durée l'exige, les autres meilleurs moments de la vidéo (images fortes, émotion, commentateur qui s'enflamme), par ordre d'importance ;
- le commentateur doit être fort (voix qui monte) et la phrase finie avant la coupe ; pas de générique, pas de plans de publicité, pas de logos plein écran, évite les ralentis si l'action en direct existe ;
- les séquences se suivent dans l'ordre chronologique de la vidéo ; deux séquences ne se chevauchent pas ; « debut » = début de la séquence.
Temps depuis le début de la vidéo au format TEXTE "MM:SS.d" (ex. "01:23.5"). Pour chaque séquence : "debut", "fin", "impact" (geste ou émotion maximale), "note" (/10), "cadre" ("serre" si on voit bien les joueurs, "large" sinon), "description" (une phrase), {zone}.
Réponds uniquement en JSON : {{"sequences": [ ... ]}}"""


def analyser(m, dur_src):
    import analyse as A
    c = C.cfg()
    txt = PROMPT.format(moment=m["moment"], dmin=DMIN, dmax=DMAX, cible=(DMIN + DMAX) / 2, zone=cadrage.CONSIGNE_ZONE) + A.bloc_consignes()
    if m.get("citation"): txt += f"\nUne des séquences DOIT contenir en entier le moment où le commentateur dit « {m['citation']} » (phrase culte, affichée à l'écran)."
    body = {"contents": [{"parts": [{"file_data": {"file_uri": m["url"], "mime_type": "video/*"}}, {"text": txt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    out = A._analyser(body, c.get("gemini_model", "gemini-flash-latest"))
    seqs = []
    for s in out.get("sequences", []):
        try:
            d, e, i = (A.secondes(s[k]) for k in ("debut", "fin", "impact"))
        except Exception: continue
        if e <= d or d > dur_src: continue
        seqs.append({**s, "debut": max(0.0, d), "fin": min(e, dur_src), "impact": min(max(i, d), e)})
    seqs.sort(key=lambda s: s["debut"])
    return seqs, out.get("tokens")


def ajuster(seqs, src):
    """Durée totale dans [DMIN, DMAX] : on retire les séquences les moins bien notées si c'est trop long, on rallonge sinon."""
    seqs = [dict(s) for s in seqs]
    seqs[0]["debut"] = max(0.0, seqs[0]["debut"] - AVANT)                       # 2,5 s de plus : le titre ne cache rien
    long = lambda: sum(s["fin"] - s["debut"] for s in seqs)
    while long() > DMAX and len(seqs) > 1:
        i = min(range(len(seqs)), key=lambda k: (float(seqs[k].get("note", 5)) + (99 if k == 0 else 0)))
        seqs.pop(i)
    if long() > DMAX:
        seqs[0]["fin"] = seqs[0]["debut"] + DMAX - 2
    return seqs


def tb(d, t, ft): b = d.textbbox((0, 0), t, font=ft); return b[2] - b[0], b[3] - b[1], b


def base_png(rang, path):
    B.ombre(path, 420); im = Image.open(path); d = ImageDraw.Draw(im)
    d.text((70, 110), "TOP 50", font=f(46), fill=G); d.text((70, 170), "SPORT FR", font=f(46), fill=WH)
    ft = f(110); w = tb(d, str(rang), ft)[0]; d.text((W - 70 - w, 80), str(rang), font=ft, fill=WH)
    d.text((W - 70 - tb(d, "/50", f(36))[0], 215), "/50", font=f(36), fill=G); im.save(path)


def bloc_titre(lignes, hl, size=84, x0=70):
    """Bloc 1080x700 RGBA (titre commençant à y=120), aligné à gauche, ligne `hl` sur cadre vert."""
    im = Image.new("RGBA", (W, 700), (0, 0, 0, 0)); d = ImageDraw.Draw(im); y = 120
    for k, t in enumerate(lignes):
        s = size
        while tb(d, t, f(s))[0] > W - 2 * x0 - 50 and s > 40: s -= 4
        ft = f(s); w, h, b = tb(d, t, ft)
        if k == hl:
            d.rounded_rectangle([x0 - 22, y, x0 - 22 + w + 44, y + h + 28], 18, fill=G + (255,)); d.text((x0 - b[0], y + 14 - b[1]), t, font=ft, fill=N)
            y += size + 52
        else:
            d.text((x0 - b[0], y - b[1]), t, font=ft, fill=WH); y += size + 30
    return im, y - 120


def frames_titre(lignes, hl, dossier, fps=30):
    """Pop à 2,5 s : gonfle de 6 % en 0,15 s puis se rétracte en s'effaçant (0,15 s) ; vidéo d'1 s de plus de marge."""
    os.makedirs(dossier, exist_ok=True); bl, hb = bloc_titre(lignes, hl); cx, cy = W / 2, 120 + hb / 2
    n = int((POP_T + 0.4) * fps)
    for i in range(n):
        t = i / fps; sc, a = 1.0, 1.0
        if t >= POP_T:
            u = t - POP_T
            if u < 0.15: sc = 1 + 0.06 * (u / 0.15)
            elif u < 0.30: k = (u - 0.15) / 0.15; sc = 1.06 * (1 - k); a = 1 - k
            else: sc, a = 0, 0
        out = Image.new("RGBA", (W, 700), (0, 0, 0, 0))
        if a > 0 and sc > 0.02:
            l = bl.resize((max(1, int(W * sc)), max(1, int(700 * sc))), Image.BILINEAR)
            if a < 1: l.putalpha(l.getchannel("A").point(lambda v: int(v * a)))
            out.paste(l, (int(cx - cx * sc), int(cy - cy * sc)), l)
        out.save(f"{dossier}/{i:03d}.png")


def monter(src, m, seqs, out):
    tmp = os.path.dirname(out) + "/tmp_" + os.path.basename(out)[:-4]; os.makedirs(tmp, exist_ok=True)
    clips = []
    for i, s in enumerate(seqs):
        fin = B.fin_de_phrase(src, s["fin"]) if s.get("garder_phrase", True) else s["fin"]; s["fin_coupe"] = round(fin, 2)
        fn = f"{tmp}/{i:02d}.mp4"; clips.append((fn, B.morceau(src, s, s["debut"], fin, fn)))
    ins = sum((["-i", fn] for fn, _ in clips), []); fv, fa, pv, pa, off = [], [], "[0:v]", "[0:a]", 0.0
    for i in range(1, len(clips)):
        off += clips[i - 1][1] - B.FONDU
        fv.append(f"{pv}[{i}:v]xfade=transition=fade:duration={B.FONDU}:offset={off:.3f}[v{i}]"); pv = f"[v{i}]"
        fa.append(f"{pa}[{i}:a]acrossfade=d={B.FONDU}:c1=tri:c2=tri[a{i}]"); pa = f"[a{i}]"
    total = off + clips[-1][1]; starts = [0.0]
    for i in range(1, len(clips)): starts.append(starts[-1] + clips[i - 1][1] - B.FONDU)
    if fv: B.run([*ins, "-filter_complex", ";".join(fv + fa), "-map", pv, "-map", pa, *B.ENC, f"{tmp}/corps.mp4"])
    else: B.run([*ins, *B.ENC, f"{tmp}/corps.mp4"])
    base_png(m["rang"], f"{tmp}/base.png"); frames_titre(m["titre"], m.get("hl", 1), f"{tmp}/t")
    phrase = citation.preparer(f"{tmp}/corps.mp4", m, f"{tmp}/c")      # phrase culte, au moment où elle est dite
    entree = ["-itsoffset", f"{phrase[0]:.3f}", "-framerate", "30", "-i", phrase[1]] if phrase else []
    fin_v = (f"[a][2:v]overlay=0:960:eof_action=pass[b];[b][3:v]overlay=0:{citation.Y_BLOC}:eof_action=pass,format=yuv420p[v];" if phrase
             else "[a][2:v]overlay=0:960:eof_action=pass,format=yuv420p[v];")
    B.run(["-i", f"{tmp}/corps.mp4", "-loop", "1", "-framerate", "30", "-i", f"{tmp}/base.png", "-framerate", "30", "-i", f"{tmp}/t/%03d.png", *entree,
           "-filter_complex", f"[0:v][1:v]overlay=0:0:shortest=1[a];" + fin_v +
                              f"[0:a]afade=t=out:st={max(0, total - 0.6):.2f}:d=0.6[au]",
           "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "12M", "-bufsize", "24M",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
    B.run(["-ss", "4", "-i", out, "-frames:v", "1", "-q:v", "3", out.replace(".mp4", "_cover.jpg")])    # couverture : après le pop du titre
    shutil.rmtree(tmp, ignore_errors=True)
    return {"format": "top50", "duree": round(total, 2), "nb_actions": len(seqs), "drops": [],
            "segments_edit": [["action", round(starts[i], 2), round(s["debut"], 2), 1.0, i] for i, s in enumerate(seqs)]}


def source_en_reserve(vid, dossier):
    """Vidéo mise de côté par sources-top50.yml (artefact « src-<id> », 90 jours). None si absente : on passe par YouTube."""
    depot = os.environ.get("GITHUB_REPOSITORY")
    if not (depot and os.environ.get("GH_TOKEN")): return None
    r = subprocess.run(["gh", "api", f"repos/{depot}/actions/artifacts?name=src-{vid}&per_page=20"], capture_output=True, text=True)
    try: a = max((x for x in json.loads(r.stdout)["artifacts"] if not x["expired"]), key=lambda x: x["created_at"])
    except (ValueError, KeyError): return None
    r = subprocess.run(["gh", "run", "download", str(a["workflow_run"]["id"]), "-R", depot, "-n", a["name"], "-D", dossier], capture_output=True, text=True)
    f = f"{dossier}/src.mp4"
    if r.returncode or not os.path.exists(f): print("réserve illisible :", r.stderr.strip()[:200]); return None
    print("  source prise dans la réserve"); return f


def telecharger(url, dossier):
    f = source_en_reserve(url.split("v=")[-1], dossier)
    if f: return f
    cmd = ["yt-dlp", "-4", "-q", "--no-warnings", "--no-playlist", "-S", "res:1440,tbr", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "-o", f"{dossier}/src.%(ext)s", url]
    ck = os.environ.get("YT_COOKIES")
    if ck: open(f"{dossier}/cookies.txt", "w").write(ck.strip() + "\n"); cmd[1:1] = ["--cookies", f"{dossier}/cookies.txt"]
    r = subprocess.run(cmd, capture_output=True, text=True); g = glob.glob(f"{dossier}/src.mp4")
    if r.returncode or not g: raise RuntimeError("yt-dlp : " + (r.stderr.strip().splitlines() or ["échec"])[-1][:300])
    return g[0]


def produire(m, sortie):
    """Monte un moment. Renvoie (mp4, séquences, méta, tokens)."""
    os.makedirs(sortie, exist_ok=True); dossier = f"/tmp/top50_{m['rang']}"; os.makedirs(dossier, exist_ok=True)
    src = telecharger(m["url"], dossier); dur = B.duree(src)
    seqs, tokens = analyser(m, dur); assert seqs, "Gemini n'a rendu aucune séquence"
    seqs = ajuster(seqs, src); out = f"{sortie}/{m['rang']:02d}.mp4"
    meta = monter(src, m, seqs, out)
    print(f"#{m['rang']} OK : {meta['duree']} s, {len(seqs)} séquences")
    return out, seqs, meta, tokens, src


if __name__ == "__main__":
    produire(json.load(open(sys.argv[1])), sys.argv[2])
