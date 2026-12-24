#!/usr/bin/env python3
"""Le Lobby SPORT — choix des actions par Gemini Flash (palier gratuit de l'API), à partir du lien YouTube.

Gemini lit la vidéo YouTube directement (pas besoin de la télécharger pour l'analyse).
Sortie : liste d'actions {debut, fin, impact, type, joueur, note, replays, reaction, titre, mot, legende}.
Secret : GEMINI_API_KEY.

  analyse.py <url_youtube>      -> affiche le JSON (test)
"""
import base64, json, os, re, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
from cadrage import CONSIGNE_ZONE

API = "https://generativelanguage.googleapis.com/v1beta/models"
TYPES = ["dunk", "alley-oop", "contre", "trois_points", "crossover", "panier_decisif", "passe", "but", "essai", "arret", "plaquage", "geste_technique", "autre"]

PROMPT = """Tu es monteur vidéo pour « Le Lobby SPORT », un compte Instagram/TikTok français qui publie des edits courts (10-15 s) d'UNE action de sport, très soignés (ralentis, flashs, noir et blanc).

Regarde ce résumé de match et choisis les {n} actions les plus spectaculaires (celles qu'un fan partagerait). Pour chacune donne les temps depuis le début de la vidéo au format TEXTE "MM:SS.d" (ex. "01:23.5" pour 1 min 23,5 s ; toujours avec les deux-points) :
- "debut" : début de l'action en direct (2-4 s avant l'impact, quand l'action se lance) ;
- "fin" : fin de l'action en direct, avant la coupe vers un autre plan ;
- "impact" : l'instant précis du geste (ballon qui touche le cercle sur un dunk, main sur le ballon pour un contre, lâcher du tir pour un 3 pts, changement d'appui pour un crossover) ;
- "replays" : liste de ["MM:SS.d", "MM:SS.d"] des ralentis/autres angles de CETTE action s'ils existent dans la vidéo, sinon [] ;
- "reaction" : ["MM:SS.d", "MM:SS.d"] d'un gros plan du joueur ou du banc juste après, sinon null ;
- "type" : un de {types} ;
- "joueur" : nom usuel en France (ex. « Wemby », « LeBron ») ;
- "note" : spectacle sur 10 (10 = action de l'année) ;
- "titre" : titre en français, MAJUSCULES, 3 à 7 mots, accrocheur, style média sport FR (ex. « WEMBY DÉCOLLE AU-DESSUS DE TOUT LE MONDE ») ;
- "mot" : 1 ou 2 mots du titre à surligner (le plus fort) ;
- "legende" : description Instagram en français, 1 à 2 phrases courtes, ton direct, qui finit par une question au public.

Ligne éditoriale : public FRANÇAIS. À spectacle comparable, préfère TOUJOURS une action d'un joueur français ({fr}) ; écris son nom en entier pour qu'on le reconnaisse. Ne retiens que des actions dont le geste final se voit nettement à l'image (pas de plan coupé avant le panier).

N'invente rien : si tu n'es pas sûr du nom du joueur, décris-le (« le pivot des Spurs »). Ignore les plans de publicité, interviews et tableaux.
Réponds uniquement en JSON : {{"match": "équipe A vs équipe B", "actions": [ ... ]}}"""


def bloc_consignes():
    """Consignes apprises par le juge Claude et les retours d'Alix (memoire/consignes.md), prioritaires."""
    txt = C.consignes()
    return f"\n\nCONSIGNES APPRISES (erreurs déjà commises sur ce compte, à respecter en priorité) :\n{txt}" if txt else ""


def secondes(v):
    if isinstance(v, (int, float)): return float(v)
    m = re.match(r"^\s*(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\s*$", str(v))
    if m: return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return float(v)


def propre(a):
    for k in ("debut", "fin", "impact"): a[k] = secondes(a[k])
    a["replays"] = [[secondes(d), secondes(f)] for d, f in a.get("replays") or [] if secondes(f) > secondes(d)]
    r = a.get("reaction")
    a["reaction"] = [secondes(r[0]), secondes(r[1])] if r and len(r) == 2 and secondes(r[1]) > secondes(r[0]) else None
    if a.get("type") not in TYPES: a["type"] = "autre"
    if not (a["debut"] <= a["impact"] <= a["fin"]): a["impact"] = min(max(a["impact"], a["debut"]), a["fin"])
    return a


# Quota gratuit Gemini Flash : ~20 requêtes par jour, PAR MODÈLE (jour du Pacifique). Modèle saturé (503), muet ou à court de
# quota : on passe au modèle Flash suivant (jamais Flash Lite, trop faible pour choisir des séquences). Si tous ont épuisé leur
# quota du jour, on arrête net la session (la vidéo reste « nouveau » pour la prochaine).
QUOTA_JOUR_EPUISE = False
MODELES_MAX, ESSAIS_PAR_MODELE = 4, 2
_MODELES = None
_HORS = {}                                               # modèles écartés pour ce passage : {nom: "quota" ou "panne"}

class QuotaJour(RuntimeError):
    pass


def modeles(prefere):
    """Le modèle préféré, puis les autres modèles Flash visibles par la clé, du plus récent au plus ancien."""
    global _MODELES
    if _MODELES is None:
        code, j, _ = C.http("GET", f"{API}?pageSize=200", headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=60)
        noms = [m["name"].split("/", 1)[1] for m in j.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])] if code == 200 else []
        flash = [n for n in noms if re.match(r"^gemini-[\d.]+-flash(-preview)?(-\d\d-\d{4})?$", n)]
        _MODELES = sorted(flash, key=lambda n: (-float(re.search(r"gemini-(\d+(?:\.\d+)?)", n).group(1)), "preview" in n))
    return ([prefere] + [n for n in _MODELES if n != prefere])[:MODELES_MAX]


def appeler(body, prefere, timeout=300):
    """Réponse brute de Gemini, en changeant de modèle si besoin. Lève QuotaJour si tous les modèles ont épuisé leur quota."""
    global QUOTA_JOUR_EPUISE
    liste, derniere = modeles(prefere), ""
    for model in liste:
        if model in _HORS: continue
        for essai in range(ESSAIS_PAR_MODELE):
            code, j, _ = C.http("POST", f"{API}/{model}:generateContent", json.dumps(body).encode(),
                                {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=timeout)
            if code == 200:
                if model != prefere: print(f"Gemini : réponse de {model} (modèle de secours)")
                return j
            derniere = f"{model} {code}"
            print(f"Gemini {derniere} : {str(j)[:300]}")
            if code == 429 and "PerDay" in json.dumps(j): _HORS[model] = "quota"; break
            if code not in (429, 500, 503): break        # muet (0), inconnu (404), refusé : inutile d'insister
            if essai + 1 < ESSAIS_PAR_MODELE: time.sleep(30)
        _HORS.setdefault(model, "panne")
    if all(_HORS.get(m) == "quota" for m in liste):
        QUOTA_JOUR_EPUISE = True
        raise QuotaJour("quota Gemini du jour épuisé")
    raise RuntimeError(f"Gemini indisponible sur {len(liste)} modèles (dernier : {derniere or 'déjà écartés'})")


def analyser(url, n=None):
    c = C.cfg(); n = n or c.get("actions_par_video", 2)
    body = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}},
                                    {"text": PROMPT.format(n=n, types=", ".join(TYPES), fr=", ".join(c.get("joueurs_fr", [])) or "aucun")
                                             + bloc_consignes()}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3,
                                 "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    model = c.get("gemini_model", "gemini-flash-latest")
    for essai_json in range(2):                          # Gemini rend parfois un JSON cassé : on redemande une fois
        try: return _analyser(body, model)
        except json.JSONDecodeError as e:
            print("JSON Gemini illisible :", e)
            if essai_json: raise


def _analyser(body, model):
    c = C.cfg()
    j = appeler(body, model)
    txt = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
    out = json.loads(re.sub(r"^```(?:json)?|```$", "", txt.strip()))
    fr = [n.lower() for n in c.get("joueurs_fr", [])]
    for a in out.get("actions", []):
        propre(a); nom = (a.get("joueur") or "").lower()
        a["fr"] = any(n in nom or nom in n for n in fr if len(nom) > 3)
        a["note_eff"] = min(10.0, float(a.get("note", 0)) + (c.get("bonus_fr_action", 1.0) if a["fr"] else 0))
    out["actions"] = sorted(out.get("actions", []), key=lambda a: -a["note_eff"])
    out["tokens"] = j.get("usageMetadata", {}).get("totalTokenCount")
    return out


# ---------- 2e passe : timing précis sur l'extrait téléchargé ----------
PROMPT_FIN = """Cet extrait d'un résumé de match contient l'action suivante : {desc}.
En haut à gauche de chaque image, un compteur affiche le temps de la vidéo d'origine en secondes (ex. « 462.3 »). Toutes tes réponses doivent être des valeurs LUES sur ce compteur.

Donne :
- "impact" : l'image exacte du geste dans le PLAN EN DIRECT (ballon qui traverse/touche le cercle sur un dunk ou alley-oop, main sur le ballon pour un contre, lâcher du ballon pour un tir, changement d'appui pour un crossover) ;
- "direct" : [debut, fin] du plan en direct qui contient l'action (de la relance de l'action jusqu'à la coupe vers un autre plan) ;
- "replay" : {{"debut": x, "fin": y, "impact": z}} si un ralenti ou un autre angle de CETTE action apparaît, sinon null ;
- "reaction" : [debut, fin] d'un gros plan du joueur ou d'une célébration juste après, sinon null ;
- "centre" : liste de [temps, x] toutes les 0,5 s pendant le plan en direct ET le replay, où x (0 = bord gauche, 1 = bord droit) est la position horizontale du ballon ou du joueur qui le porte ; au moment de l'impact, le cercle ;
- {zone} ;
- "visible" : true si le geste final se voit nettement, false sinon.
Réponds uniquement en JSON."""


def extrait_chrono(src, a, b, out):
    """Extrait 640 px de large avec le temps d'origine incrusté (Gemini lit le compteur : pas d'ambiguïté d'origine)."""
    font = f"{C.ROOT}/scripts/fonts/Unbounded-ExtraBold.ttf"
    T = f"(t+{a:.3f})"
    txt = f"%{{eif\\:floor({T})\\:d}}.%{{eif\\:mod(floor({T}*10)\\,10)\\:d}}"
    vf = (f"scale=640:-2,fps=10,drawtext=fontfile={font}:text='{txt}':x=12:y=12:fontsize=34:fontcolor=yellow:"
          f"box=1:boxcolor=black@0.8:boxborderw=8")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.2f}", "-i", src, "-t", f"{b - a:.2f}", "-vf", vf,
                        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", out], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-500:])


def affiner(src, action, duree_src=None):
    """Renvoie l'action avec impact/direct/replay/centre précis (lecture à 6 i/s d'un extrait de ~20 s). En cas d'échec : action inchangée."""
    if QUOTA_JOUR_EPUISE: return action
    c = C.cfg(); a = max(0.0, action["debut"] - 3); b = action["fin"] + 14
    if duree_src: b = min(b, duree_src)
    desc = f"{action.get('type')} de {action.get('joueur')} (« {action.get('titre')} »), vers {action['impact']:.0f} s"
    try:
        tmp = tempfile.mkdtemp(prefix="fin_"); f = f"{tmp}/x.mp4"; extrait_chrono(src, a, b, f)
        data = base64.b64encode(open(f, "rb").read()).decode()
        body = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": data}, "video_metadata": {"fps": 6}},
                                        {"text": PROMPT_FIN.format(desc=desc, zone=CONSIGNE_ZONE) + bloc_consignes()}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
        model = c.get("gemini_model", "gemini-flash-latest")
        j = appeler(body, model)
        txt = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
        r = json.loads(re.sub(r"^```(?:json)?|```$", "", txt.strip()))
    except Exception as e:
        print("affinage raté :", str(e)[:200]); return action
    dans = lambda t: a <= t <= b
    out = {**action, "affine": {k: r.get(k) for k in ("impact", "direct", "replay", "reaction", "visible")}}
    try:
        imp = secondes(r["impact"])
        if dans(imp) and abs(imp - action["impact"]) < 8: out["impact_gemini"], out["impact"] = action["impact"], imp
        d = r.get("direct")
        if d and len(d) == 2 and secondes(d[0]) < out["impact"] < secondes(d[1]):
            out["debut"], out["fin"] = secondes(d[0]), secondes(d[1])
        rp = r.get("replay")
        if isinstance(rp, dict) and all(k in rp for k in ("debut", "fin", "impact")):
            rd, rf, ri = (secondes(rp[k]) for k in ("debut", "fin", "impact"))
            if dans(rd) and rd <= ri <= rf and rd > out["impact"]: out["replay"] = [rd, rf, ri]
        rc = r.get("reaction")
        if rc and len(rc) == 2 and secondes(rc[1]) > secondes(rc[0]) > out["impact"]: out["reaction"] = [secondes(rc[0]), secondes(rc[1])]
        pts = sorted((secondes(t), min(1.0, max(0.0, float(x)))) for t, x in (r.get("centre") or []) if dans(secondes(t)))
        if len(pts) >= 2: out["centre"] = pts
        if r.get("zone"): out["zone"] = r["zone"]
        out["visible"] = r.get("visible", True) is not False
    except Exception as e: print("affinage illisible :", str(e)[:200])
    return out


if __name__ == "__main__":
    print(json.dumps(analyser(sys.argv[1]), ensure_ascii=False, indent=1))
