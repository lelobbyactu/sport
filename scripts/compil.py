#!/usr/bin/env python3
"""Le Lobby SPORT — compil best-of de 20 à 40 s (4 à 6 actions), effets choisis action par action.

Décision d'Alix (19/12/2026) : des compils plutôt qu'une action seule, et un montage « réfléchi » : chaque action reçoit
l'effet qui la sert, jamais la même recette partout. Réalisateur : Gemini propose le plan de montage (actions, ordre,
effet, transition, raison), le juge Claude le corrige en V2 si besoin (champ consignes_v2.plan). GitHub ne fait que rendre.

Palette d'effets (une action = un effet principal) :
  aucun           l'action se suffit (geste lisible, rapide) : direct seul
  ralenti_rampe   vitesse normale -> ralenti x0,4 autour du geste -> vitesse normale (dunk, envol, frappe)
  arret_image     arrêt sur image ~0,6 s au contact, léger zoom (contre, tacle, arrêt du gardien)
  zoom_impact     zoom progressif vers l'action jusqu'au geste (passe décisive, dribble, geste technique)
  replay_ralenti  direct, puis le geste revu au ralenti, sous un autre angle s'il existe (but, action qui va vite)
Options par action : "flash" (flash en dégradé, pic pile sur le geste), "reaction" ([debut, fin] d'un gros plan d'émotion
ajouté après l'action). Transitions vers l'action suivante : "coupe", "fondu" (0,3 s), "flash" (fondu par le blanc 0,25 s).
Règle de variété (appliquée par le code) : jamais deux fois de suite le même effet, et pas plus de 2 fois le même dans
une compil. Mise en page : vidéo 4:5 (1080x1350) recadrée sur l'action, sur un fond flou de la même image, titre court
(2 lignes max) au-dessus.

  compil.py <source.mp4> <plan.json> <sortie.mp4>      (test local, aucun appel Gemini)
"""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C, montage as M

W, H, FPS = 1080, 1920, 30
VW, VH, VY = 1080, 1350, 400                     # zone vidéo 4:5 ; le titre (300 px) se pose juste au-dessus
EFFETS = ("aucun", "ralenti_rampe", "arret_image", "zoom_impact", "replay_ralenti")
TRANSITIONS = {"coupe": ("fade", 0.04), "fondu": ("fade", 0.3), "flash": ("fadewhite", 0.25)}
DEFAUT_PAR_TYPE = {"dunk": "ralenti_rampe", "alley-oop": "ralenti_rampe", "contre": "arret_image", "passe": "zoom_impact",
                   "crossover": "zoom_impact", "trois_points": "replay_ralenti", "panier_decisif": "replay_ralenti",
                   "but": "replay_ralenti", "arret": "arret_image", "essai": "ralenti_rampe", "autre": "aucun"}
ENC = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", "-r", str(FPS)]
GRADE = "eq=contrast=1.08:saturation=1.12"
INTERP = f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"

PROMPT = """Tu es le réalisateur de « Le Lobby SPORT », un compte Instagram/TikTok français qui raconte les ÉMOTIONS du sport. Référence : les reels de l'équipe de France de foot (montage soigné, chaque effet sert l'action).

Regarde ce résumé de match et construis UNE compil best-of de {dmin} à {dmax} secondes avec {nmin} à {nmax} actions (les plus fortes, celles qu'un fan partagerait). Pour chaque action, donne les temps depuis le début de la vidéo au format TEXTE "MM:SS.d" (ex. "01:23.5") :
- "debut", "fin" : le plan en direct de l'action (de quand elle se lance jusqu'à la coupe), "impact" : l'instant précis du geste (ballon dans le cercle / le filet, main sur le ballon, frappe, contact) ;
- "replays" : [["MM:SS.d", "MM:SS.d"], …] des ralentis ou autres angles de CETTE action, sinon [] ; "reaction" : ["MM:SS.d", "MM:SS.d"] d'un gros plan d'émotion juste après (joueur, banc, public), sinon null ;
- "type" : un de {types} ; "joueur" : nom usuel en France ; "note" : spectacle sur 10 ;
- "effet" : l'effet qui SERT cette action, un de :
    aucun (geste déjà lisible et rapide), ralenti_rampe (vitesse normale puis ralenti autour du geste : envol, dunk, frappe),
    arret_image (figer le contact : contre, tacle, parade), zoom_impact (zoom progressif : passe, dribble, geste technique),
    replay_ralenti (direct puis le geste revu au ralenti, idéal s'il existe un autre angle : but, tir de loin) ;
- "pourquoi" : une phrase qui justifie l'effet par ce qu'on voit ;
- "flash" : true si un flash pile sur le geste renforce le moment (but, dunk décisif), false sinon (pas plus de 2 par compil) ;
- "transition" : vers l'action suivante, un de coupe, fondu, flash ;
- "rang" : position de l'action dans la compil (1 = la première montrée) ;
- "garder_reaction" : true si le gros plan d'émotion doit suivre l'action (au moins une fois, de préférence la dernière action).
Règles : l'ordre de montage est donné par "rang" (pas forcément l'ordre du match) ; commence par une action très forte (accroche dans les 2 premières secondes) et finis sur la plus forte ou la plus émouvante ; jamais deux fois de suite le même effet ; chaque action fait 3 à 7 secondes à l'écran.
Donne aussi pour la compil : "titre" (français, MAJUSCULES, 3 à 6 mots, court : il tient sur 2 lignes), "mot" (1 ou 2 mots du titre à surligner), "legende" (1 à 2 phrases, ton direct, finit par une question au public).
Ligne éditoriale : public FRANÇAIS ; à spectacle égal, préfère un joueur français ({fr}). Ne retiens que des gestes qu'on VOIT (pas de plan trop large, pas de tableau, pas les 25 dernières secondes du résumé).
Réponds uniquement en JSON : {{"match": "équipe A vs équipe B", "titre": "…", "mot": "…", "legende": "…", "actions": [ … ]}}"""


def run(a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *a], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-1200:])


def duree(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


# ---------- plan ----------
def analyser(url):
    """1re passe Gemini : la compil complète (actions + effets). Les temps sont affinés ensuite action par action."""
    import analyse as A
    c = C.cfg(); k = c.get("compil", {})
    txt = PROMPT.format(dmin=k.get("duree_min_s", 20), dmax=k.get("duree_max_s", 40), nmin=k.get("actions_min", 4),
                        nmax=k.get("actions_max", 6), types=", ".join(A.TYPES), fr=", ".join(c.get("joueurs_fr", [])) or "aucun")
    body = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}}, {"text": txt + A.bloc_consignes()}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4, "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    model = c.get("gemini_model", "gemini-flash-latest")
    for essai in range(2):
        try:
            out = A._analyser(body, model)               # applique propre() + bonus FR, mais trie par note : on remet l'ordre
            break
        except json.JSONDecodeError as e:
            print("JSON Gemini illisible :", e)
            if essai: raise
    def rang(a):
        try: return float(a.get("rang"))
        except (TypeError, ValueError): return 99 + a["debut"] / 1e4   # sans rang : ordre chronologique, après les autres
    out["actions"] = sorted(out.get("actions", []), key=rang)
    return out


def varier(actions):
    """Règle de variété : jamais deux fois de suite le même effet, 2 fois max le même ; flashs limités à 2."""
    vus = {}
    for i, a in enumerate(actions):
        e = a.get("effet") if a.get("effet") in EFFETS else DEFAUT_PAR_TYPE.get(a.get("type"), "aucun")
        prec = actions[i - 1]["effet"] if i else None
        if e == prec or vus.get(e, 0) >= 2:
            alt = [x for x in (DEFAUT_PAR_TYPE.get(a.get("type"), "aucun"), "replay_ralenti", "zoom_impact", "aucun",
                               "ralenti_rampe", "arret_image") if x != prec and vus.get(x, 0) < 2]
            a["effet_gemini"], e = e, alt[0]
        a["effet"] = e; vus[e] = vus.get(e, 0) + 1
        if a.get("transition") not in TRANSITIONS: a["transition"] = "coupe"
    for a in [a for a in actions if a.get("flash")][2:]: a["flash"] = False
    if actions and not any(a.get("garder_reaction") and a.get("reaction") for a in actions):
        avec = [a for a in actions if a.get("reaction")]
        if avec: avec[-1]["garder_reaction"] = True
    return actions


def appliquer_corrections(actions, cons):
    """Corrections du juge Claude (consignes_v2) : plan = [{"i": n, champ: valeur, "retirer": bool}], ordre = [indices]."""
    acts = [dict(a) for a in actions]
    for p in cons.get("plan") or []:
        i = p.get("i")
        if isinstance(i, int) and 0 <= i < len(acts):
            acts[i].update({k: v for k, v in p.items() if k != "i"})
    if isinstance(cons.get("ordre"), list) and sorted(cons["ordre"]) == sorted(set(cons["ordre"])):
        acts = [acts[i] for i in cons["ordre"] if 0 <= i < len(acts)]
    return varier([a for a in acts if not a.get("retirer")])


# ---------- rendu d'une action ----------
def flash_expr(p, up=0.07, down=0.18, k=0.75):
    """Flash en dégradé : la lumière monte en 0,07 s, pic pile sur le geste (p, temps local), redescend en 0,18 s."""
    a, b = p - up, p + down
    return (f"eq=brightness='if(between(t\\,{a:.3f}\\,{p:.3f})\\,{k}*(t-{a:.3f})/{up}\\,"
            f"if(between(t\\,{p:.3f}\\,{b:.3f})\\,{k}*(1-(t-{p:.3f})/{down})\\,0))':eval=frame")


def cadre(sw, sh, centre, a, b):
    if sw > sh:
        pts = [p for p in (centre or []) if a - 1 <= p[0] <= b + 1]
        cx = M.expr_x(M.lisse(pts), a) if len(pts) >= 2 else "0.5"
        return (f"crop=w=ih*4/5:h=ih:x=clip(({cx})*iw-ih*2/5\\,0\\,iw-ih*4/5):y=0,"
                f"scale={VW}:{VH}:flags=lanczos,unsharp=5:5:0.5,setsar=1")
    return f"scale={VW}:{VH}:force_original_aspect_ratio=increase:flags=lanczos,crop={VW}:{VH},setsar=1"


def morceau(src, sw, sh, a, b, vitesse, centre, out, extra=""):
    vf = cadre(sw, sh, centre, a, b)
    vf += f",setpts={1 / vitesse:.4f}*PTS,{INTERP}" if vitesse < 1 else f",fps={FPS}"
    vf += f",{GRADE}" + (f",{extra}" if extra else "")
    run(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src, "-vf", vf, *ENC, out])
    return duree(out)


def rendre_action(src, sw, sh, act, tmp, i):
    """Rend une action (4:5, sans son) selon son effet. Renvoie (fichier, durée, instants du geste dans le clip, segments)."""
    e, imp, centre = act["effet"], act["impact"], act.get("centre")
    d0, f0, _ = M.plan_direct(src, act)
    if act.get("direct_force"): d0, f0 = act["direct_force"]
    parts, gestes, segs, t = [], [], [], 0.0

    def ajoute(nom, a, b, vit=1.0, flash_a=None, extra=""):
        nonlocal t
        if b - a < 0.05: return
        f = f"{tmp}/{i:02d}_{len(parts):02d}_{nom}.mp4"
        fx = ",".join(x for x in (extra, flash_expr((flash_a - a) / vit) if flash_a is not None else "") if x)
        d = morceau(src, sw, sh, a, b, vit, centre, f, fx)
        parts.append(f); segs.append([nom, round(a, 2), round(b, 2), vit, round(t, 2)]); t += d

    fl = imp if act.get("flash") else None
    if e == "ralenti_rampe":
        av, ap = C.reglages().get("rampe_avant_s", 0.7), C.reglages().get("rampe_apres_s", 0.4)
        ajoute("direct", d0, imp - av)
        gestes.append(t + av / 0.4); ajoute("ralenti", imp - av, imp + ap, 0.4, fl)
        ajoute("direct", imp + ap, f0)
    elif e == "arret_image":
        ajoute("direct", d0, imp); gestes.append(t)
        f = f"{tmp}/{i:02d}_{len(parts):02d}_arret.mp4"
        run(["-ss", f"{imp:.3f}", "-i", src, "-frames:v", "1", "-vf", cadre(sw, sh, centre, imp, imp), f + ".png"])
        z = f"zoompan=z='1+0.006*on':x='iw/2-(iw/zoom/2)':y='ih*0.45-(ih/zoom/2)':d=1:s={VW}x{VH}:fps={FPS}"
        run(["-loop", "1", "-framerate", str(FPS), "-t", "0.6", "-i", f + ".png", "-vf",
             f"{z},{GRADE}" + (f",{flash_expr(0.07)}" if fl is not None else ""), *ENC, f])
        parts.append(f); segs.append(["arret", round(imp, 2), round(imp, 2), 0, round(t, 2)]); t += duree(f)
        ajoute("direct", imp, f0)
    elif e == "zoom_impact":
        dz = max(0.5, imp - d0)
        z = (f"zoompan=z='min(1+{0.25 / (dz * FPS):.5f}*on\\,1.25)':x='iw/2-(iw/zoom/2)':y='ih*0.45-(ih/zoom/2)'"
             f":d=1:s={VW}x{VH}:fps={FPS}")
        gestes.append(t + imp - d0); ajoute("zoom", d0, f0, 1.0, fl, z)
    else:   # aucun, replay_ralenti
        gestes.append(t + imp - d0); ajoute("direct", d0, f0, 1.0, fl)
        if e == "replay_ralenti":
            rp = act.get("replay") or ([*act["replays"][0], None] if act.get("replays") else None)
            if rp and rp[2] is not None: a, b, g = max(rp[0], rp[2] - 0.8), min(rp[1], rp[2] + 0.5), rp[2]
            elif rp: a, b, g = rp[0], min(rp[1], rp[0] + 1.3), None
            else: a, b, g = imp - 0.8, imp + 0.5, imp
            if g is not None: gestes.append(t + (g - a) / 0.5)
            ajoute("replay", a, b, 0.5)
    r = act.get("reaction") if act.get("garder_reaction") else None
    if r: ajoute("reaction", r[0], min(r[1], r[0] + C.reglages().get("reaction_max_s", 2.0)))
    lst = f"{tmp}/{i:02d}.txt"; open(lst, "w").writelines(f"file '{p}'\n" for p in parts)
    out = f"{tmp}/{i:02d}_action.mp4"
    run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    return out, duree(out), gestes, segs, d0


# ---------- assemblage ----------
def monter_compil(src, compil, out):
    """compil = {"titre", "mot", "actions": [...]} (actions déjà passées par varier). Renvoie les infos de montage."""
    sw, sh, _ = M.probe(src)
    acts = varier(compil["actions"]); tmp = tempfile.mkdtemp(prefix="compil_")
    clips = [rendre_action(src, sw, sh, a, tmp, i) for i, a in enumerate(acts)]
    # vidéo : chaîne de xfade (coupe = fondu d'une image, fondu 0,3 s, flash = fondu par le blanc)
    ins, fc, prev, off, starts = [], [], "[0:v]", 0.0, [0.0]
    for i, (f, d, *_r) in enumerate(clips): ins += ["-i", f]
    for i in range(1, len(clips)):
        tr, td = TRANSITIONS[acts[i - 1]["transition"]]
        off += clips[i - 1][1] - td; starts.append(off)
        fc.append(f"{prev}[{i}:v]xfade=transition={tr}:duration={td}:offset={off:.3f}[x{i}]"); prev = f"[x{i}]"
    total = off + clips[-1][1]
    # son : l'ambiance de chaque action, mise bout à bout au rythme des transitions
    sons = []
    for i, (f, d, g, segs, d0) in enumerate(clips):
        long = (starts[i + 1] - starts[i]) if i + 1 < len(clips) else d
        a = f"{tmp}/{i:02d}.wav"
        run(["-ss", f"{d0:.3f}", "-t", f"{long:.3f}", "-i", src, "-vn", "-ac", "2", "-ar", "48000",
             "-af", f"afade=t=in:d=0.05,afade=t=out:st={max(0, long - 0.08):.3f}:d=0.08", a]); sons.append(a)
    open(f"{tmp}/sons.txt", "w").writelines(f"file '{s}'\n" for s in sons)
    run(["-f", "concat", "-safe", "0", "-i", f"{tmp}/sons.txt", "-c", "copy", f"{tmp}/son.wav"])
    vfc = ";".join(fc) + (";" if fc else "") + f"{prev}null[v]"
    run([*ins, "-filter_complex", vfc, "-map", "[v]", *ENC, f"{tmp}/v.mp4"])
    M.image_titre(compil["titre"], compil.get("mot", ""), 300, fond=False, path=f"{tmp}/titre.png")
    fc2 = (f"[0:v]split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:2,"
           f"eq=brightness=-0.18:saturation=0.9,scale={W}:{H}[bg];[bg][b]overlay=0:{VY}[c];[c][1:v]overlay=0:{VY - 290},format=yuv420p[v];"
           f"[2:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={max(0, total - 0.8):.2f}:d=0.8[au]")
    run(["-i", f"{tmp}/v.mp4", "-i", f"{tmp}/titre.png", "-i", f"{tmp}/son.wav", "-filter_complex", fc2, "-map", "[v]",
         "-map", "[au]", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "12M", "-bufsize", "24M",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{total:.3f}", out])
    gestes = [round(starts[i] + g, 2) for i, c in enumerate(clips) for g in c[2]]
    run(["-ss", f"{min(total - 0.1, gestes[0] if gestes else 1):.2f}", "-i", out, "-frames:v", "1", "-q:v", "3",
         out.replace(".mp4", "_cover.jpg")])
    seg_edit = [[s[0], round(starts[i] + s[4], 2), s[1], s[3], i] for i, c in enumerate(clips) for s in c[3]]
    return {"format": "compil", "duree": round(total, 2), "nb_actions": len(acts), "drops": gestes,
            "effets": [a["effet"] for a in acts], "transitions": [a["transition"] for a in acts[:-1]],
            "segments_edit": seg_edit}


if __name__ == "__main__":
    plan = json.load(open(sys.argv[2]))
    print(json.dumps(monter_compil(sys.argv[1], plan, sys.argv[3]), ensure_ascii=False))
