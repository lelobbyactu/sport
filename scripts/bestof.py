#!/usr/bin/env python3
"""Le Lobby SPORT — best-of d'un match (format validé par Alix le 20/12/2026).

Modèle : les edits de la campagne NBA du Lobby Actu (que de l'action, bien choisie, propre) + l'accroche des reels
Prime Video (l'action phare d'abord, en ralenti léger). Règles d'Alix :
  - accroche : l'action la plus forte au ralenti x0,65 (entre 0,60 et 0,75 : plus lent, la source YouTube se dégrade).
    Sur une source à 50 i/s, x0,65 donne encore 32 i/s réelles : aucune image inventée, aucun flou d'interpolation ;
  - pas de flash ;
  - chaque action garde la phrase du commentateur jusqu'au bout (on coupe dans le creux de voix qui suit la fin
    de l'action, 0,5 à 3 s après) ;
  - entre deux actions, un fondu très court (0,15 s, image et son) : jamais de coupe sèche.
Mise en page : vidéo 4:5 recadrée sur l'action, fond flou de la même image, titre 2 lignes au-dessus.

plan = {"titre", "mot", "accroche": n (index de l'action rejouée en ouverture), "actions": [
         {"debut", "fin", "impact", "centre": [[t, x], …] (facultatif), "joueur", "type", "note"}, …]}

  bestof.py <source.mp4> <plan.json> <sortie.mp4>      (test local, aucun appel Gemini)
"""
import json, os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C, montage as M

W, H, FPS = 1080, 1920, 30
VW, VH, VY = 1080, 1350, 400
RALENTI = 0.65
FONDU = 0.15
GRADE = "eq=contrast=1.06:saturation=1.10"
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", "-r", str(FPS),
       "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


PROMPT = """Tu es le monteur de « Le Lobby SPORT », un compte Instagram/TikTok français. Format : best-of d'un match de {dmin} à {dmax} secondes, que de l'action, comme les meilleurs comptes officiels.

Regarde ce résumé et choisis les {nmin} à {nmax} plus belles actions (celles qu'un fan partagerait : essais, buts, paniers spectaculaires, franchissements, gros plaquages, arrêts, gestes techniques). Soit les meilleures actions du match, soit celles du joueur qui a fait le match si un joueur domine. Pour chaque action, les temps depuis le début de la vidéo au format TEXTE "MM:SS.d" (ex. "01:23.5") :
- "debut" : quand l'action se lance (assez tôt pour la comprendre, 2 à 5 s avant le geste), "fin" : juste après le geste décisif (pas la célébration), "impact" : l'instant précis du geste (aplatissement, ballon dans le filet / le cercle, plaquage, arrêt) ;
- "type" : un de {types} ; "joueur" : nom usuel en France ; "equipe" : l'équipe qui réussit l'action ; "pour_france" : true si c'est l'équipe de France ou un joueur français (ou, sans Français dans le match, le camp du joueur mis en avant), false pour l'adversaire ;
- "note" : spectacle sur 10 ; "rang" : position dans le montage (1 = la première montrée) ; "cadre" : "serre" si on voit bien les joueurs (plan serré, caméra proche), "large" si ce sont des silhouettes lointaines.
Règles : plans en direct seulement (pas de replay, pas de ralenti, pas de tableau de score, pas les 25 dernières secondes) ;
- on doit COMPRENDRE l'action : "debut" = le moment où elle naît (récupération du ballon, turnover, interception, coup d'envoi du mouvement, passe qui lance l'attaque), "impact" = le geste final (essai, but, panier). Entre "debut" et "impact" il y a 5 à 9 secondes, JAMAIS plus de 10 s au total : si le mouvement est plus long, ne le retiens pas ; ne montre pas seulement le ballon qui passe la ligne ;
- "fin" = 1 seconde après le geste final, sans la célébration ;
- uniquement des actions où "pour_france" est true ; préfère les plans serrés ; les plus belles actions d'abord.
Donne aussi "score" : le score FINAL du match écrit « FRANCE 40 - 34 AFRIQUE DU SUD » (noms en français, MAJUSCULES, lu dans la vidéo, jamais inventé ; chaîne vide si tu ne le vois pas) ;
Donne aussi "accroche" : le rang de l'action la plus forte ET en plan serré (c'est elle qui ouvre la vidéo, rejouée au ralenti : jamais un plan large) ; "titre" (français, MAJUSCULES, 3 à 6 mots, accrocheur) ; "mot" (1 ou 2 mots du titre à surligner) ; "legende" (1 à 2 phrases, ton direct, finit par une question au public).
Ligne éditoriale : public FRANÇAIS ; à spectacle égal, préfère un joueur français ({fr}).
Réponds uniquement en JSON : {{"match": "équipe A vs équipe B", "titre": "…", "mot": "…", "legende": "…", "accroche": 1, "actions": [ … ]}}"""


def analyser(url):
    """1 appel Gemini : les actions du best-of, dans l'ordre de montage (les temps sont affinés ensuite par action)."""
    import analyse as A
    c = C.cfg(); k = c.get("bestof", {})
    txt = PROMPT.format(dmin=k.get("duree_min_s", 20), dmax=k.get("duree_max_s", 40), nmin=k.get("actions_min", 4),
                        nmax=k.get("actions_max", 7), types=", ".join(A.TYPES), fr=", ".join(c.get("joueurs_fr", [])) or "aucun")
    body = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}}, {"text": txt + A.bloc_consignes()}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    model = c.get("gemini_model", "gemini-flash-latest")
    for essai in range(2):
        try: out = A._analyser(body, model); break
        except json.JSONDecodeError as e:
            print("JSON Gemini illisible :", e)
            if essai: raise
    def rang(a):
        try: return float(a.get("rang"))
        except (TypeError, ValueError): return 99 + a["debut"] / 1e4
    acts = [a for a in out.get("actions", []) if a.get("pour_france") is not False]     # jamais une action adverse
    acts = sorted(acts, key=rang)
    try: r = float(out.get("accroche", 1))
    except (TypeError, ValueError): r = 1
    out["accroche"] = next((i for i, a in enumerate(acts) if rang(a) == r), 0)
    out["actions"] = acts
    return out


def image_score(texte, path):
    """Bandeau du score, sous la vidéo : pastille noire, texte blanc Unbounded, scores en vert menthe (DA du compte)."""
    from PIL import Image, ImageDraw, ImageFont
    da = C.cfg()["da"]; img = Image.new("RGBA", (W, 130), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    for taille in (46, 40, 34, 28):
        f = ImageFont.truetype(M.FONT, taille); larg = f.getlength(texte)
        if larg <= W - 160: break
    x0, y0 = (W - larg) / 2 - 34, 22
    d.rounded_rectangle([x0, y0, x0 + larg + 68, y0 + taille + 46], radius=26, fill=(17, 17, 20, 235))
    x = (W - larg) / 2
    for mot in texte.split(" "):
        chiffre = mot.strip("-").isdigit()
        d.text((x, y0 + 21), mot, font=f, fill=da["accent"] if chiffre else "#FFFFFF")
        x += f.getlength(mot + " ")
    img.save(path)


def run(a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *a], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-1200:])


def duree(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                                capture_output=True, text=True).stdout)


def fin_de_phrase(src, fin, mini=0.5, maxi=3.0):
    """Le commentateur finit sa phrase 1-2 s après l'action : on cherche le creux de son le plus net dans
    [fin + mini, fin + maxi] (RMS par tranche de 0,1 s) et on coupe là."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{fin:.2f}", "-t", f"{maxi + 0.3:.2f}", "-i", src, "-vn",
                        "-af", "asetnsamples=4800,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                        "-f", "null", "-"], capture_output=True, text=True)
    niv = [float(x) if x not in ("-inf", "inf") else -120.0 for x in re.findall(r"RMS_level=(-?[\d.inf]+)", r.stderr)]
    if not niv: return fin + 1.5
    pas = 0.1; cand = [(v, i) for i, v in enumerate(niv) if mini <= i * pas <= maxi]
    if not cand: return fin + 1.5
    # creux = minimum d'une moyenne glissante sur 0,3 s (évite de couper sur un bruit isolé)
    lisse = [(sum(niv[max(0, i - 1):i + 2]) / len(niv[max(0, i - 1):i + 2]), i) for _, i in cand]
    return fin + min(lisse)[1] * pas


ZOOM_LARGE = 1.3          # plan large : on resserre sur l'action pour qu'on voie les joueurs (la source doit être en 1440p+)


def cadre(sw, sh, centre, a, b, large=False):
    if sw > sh:
        pts = [p for p in (centre or []) if a - 1 <= p[0] <= b + 1]
        cx = M.expr_x(M.lisse(pts), a) if len(pts) >= 2 else "0.5"
        z = ZOOM_LARGE if large else 1.0
        w = f"ih*4/5/{z}"; h = f"ih/{z}"
        return (f"yadif=mode=send_frame:deint=interlaced,hqdn3d=1.2:1.2:4:4,crop=w={w}:h={h}:x=clip(({cx})*iw-({w})/2\\,0\\,iw-({w})):y=ih*0.38-({h})*0.38,"
                f"scale={VW}:{VH}:flags=lanczos,unsharp=5:5:0.6,setsar=1")
    return f"scale={VW}:{VH}:force_original_aspect_ratio=increase:flags=lanczos,crop={VW}:{VH},setsar=1"


def morceau(src, sw, sh, act, a, b, out, vitesse=1.0):
    """Un plan 4:5 avec son. Au ralenti : vidéo étirée sans interpolation, son d'ambiance du même moment
    (la voix ralentie sonne faux), baissé."""
    vf = cadre(sw, sh, act.get("centre"), a, b, large=act.get("cadre") == "large")
    if vitesse < 1:
        vf += f",setpts={1 / vitesse:.4f}*PTS"
        d = (b - a) / vitesse
        af = f"atrim=0:{d:.3f},volume=0.55,afade=t=in:d=0.1,afade=t=out:st={d - 0.2:.3f}:d=0.2"
        run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-ss", f"{max(0, a - d + (b - a)):.3f}", "-t", f"{d:.3f}",
             "-i", src, "-filter_complex", f"[0:v]{vf},fps={FPS},{GRADE}[v];[1:a]{af}[a]", "-map", "[v]", "-map", "[a]",
             *ENC, out])
    else:
        run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-vf", f"{vf},fps={FPS},{GRADE}", *ENC, out])
    return duree(out)


def borner(a, dmax=10.0, apres=1.0, dmin_avant=6.0):
    """Règle d'Alix : 6 à 10 s par action au grand maximum, que le contexte (la récupération du ballon) et la fin du geste.
    Fin = impact + 1 s (pas de célébration) ; au moins dmin_avant s de contexte avant le geste (Gemini place souvent le début
    trop tard : on ne voit alors que l'essai, sans l'action) ; si c'est plus long que dmax, on garde les dmax dernières secondes."""
    a["fin"] = min(a["fin"], a["impact"] + apres)
    if a["impact"] - a["debut"] < dmin_avant: a["debut"] = max(0.0, a["impact"] - dmin_avant)   # Gemini démarre trop tard : on remonte
    if a["fin"] - a["debut"] > dmax: a["debut"] = a["fin"] - dmax
    return a


def monter_bestof(src, plan, out):
    sw, sh, _ = M.probe(src); tmp = tempfile.mkdtemp(prefix="bestof_")
    acts = [borner(a) for a in plan["actions"]]; clips, segs, drops = [], [], []
    dmax_total = plan.get("duree_max_s", 40.0)       # 20-40 s : on retire les dernières actions (les moins fortes) tant que ça dépasse
    est = lambda L: 2.0 + sum(a["fin"] - a["debut"] + 1.0 for a in L) - FONDU * len(L)
    while len(acts) > 3 and est(acts) > dmax_total: acts = acts[:-1]
    k = plan.get("accroche", 0)
    if k is not None and 0 <= k < len(acts):           # accroche : l'action phare au ralenti, geste ~1,2 s après le début
        a = acts[k]; d0, f0 = a["impact"] - 1.3, a["impact"] + 0.7
        f = f"{tmp}/00_accroche.mp4"; clips.append((f, morceau(src, sw, sh, a, d0, f0, f, RALENTI)))
        segs.append(["accroche", d0, RALENTI, k]); drops.append(1.3 / RALENTI)
    for i, a in enumerate(acts):
        fin = fin_de_phrase(src, a["fin"]) if a.get("garder_phrase", True) else a["fin"]
        f = f"{tmp}/{i + 1:02d}_action.mp4"; clips.append((f, morceau(src, sw, sh, a, a["debut"], fin, f)))
        a["fin_coupe"] = round(fin, 2); segs.append(["action", a["debut"], 1.0, i])
    # chaîne de fondus courts (image + son)
    ins = sum((["-i", f] for f, _ in clips), []); fv, fa = [], []; pv, pa, off, starts = "[0:v]", "[0:a]", 0.0, [0.0]
    for i in range(1, len(clips)):
        off += clips[i - 1][1] - FONDU; starts.append(off)
        fv.append(f"{pv}[{i}:v]xfade=transition=fade:duration={FONDU}:offset={off:.3f}[v{i}]"); pv = f"[v{i}]"
        fa.append(f"{pa}[{i}:a]acrossfade=d={FONDU}:c1=tri:c2=tri[a{i}]"); pa = f"[a{i}]"
    total = off + clips[-1][1]
    fc = ";".join(fv + fa) if fv else "[0:v]null[v1];[0:a]anull[a1]"
    if not fv: pv, pa = "[v1]", "[a1]"
    run([*ins, "-filter_complex", fc, "-map", pv, "-map", pa, *ENC, f"{tmp}/corps.mp4"])
    M.image_titre(plan["titre"], plan.get("mot", ""), 300, fond=False, path=f"{tmp}/titre.png")
    score = (plan.get("score") or "").strip()
    if score: image_score(score, f"{tmp}/score.png")
    fc2 = (f"[0:v]split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:2,"
           f"eq=brightness=-0.18:saturation=0.9,scale={W}:{H}[bg];[bg][b]overlay=0:{VY}[c];[c][1:v]overlay=0:{VY - 290}"
           + (f"[d];[d][2:v]overlay=0:{VY + VH + 10}" if score else "") + f",format=yuv420p[v];"
           f"[0:a]afade=t=out:st={max(0, total - 0.6):.2f}:d=0.6[au]")
    run(["-i", f"{tmp}/corps.mp4", "-i", f"{tmp}/titre.png", *(["-i", f"{tmp}/score.png"] if score else []), "-filter_complex", fc2, "-map", "[v]", "-map", "[au]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "12M", "-bufsize", "24M",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
    run(["-ss", f"{drops[0] if drops else 1:.2f}", "-i", out, "-frames:v", "1", "-q:v", "3", out.replace(".mp4", "_cover.jpg")])
    return {"format": "bestof", "duree": round(duree(out), 2), "nb_actions": len(acts), "drops": [round(d, 2) for d in drops],
            "segments_edit": [[s[0], round(starts[j], 2), round(s[1], 2), s[2], s[3]] for j, s in enumerate(segs)]}


if __name__ == "__main__":
    print(json.dumps(monter_bestof(sys.argv[1], json.load(open(sys.argv[2])), sys.argv[3]), ensure_ascii=False))
