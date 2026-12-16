#!/usr/bin/env python3
"""Le Lobby SPORT — choix des actions par Gemini Flash (palier gratuit de l'API), à partir du lien YouTube.

Gemini lit la vidéo YouTube directement (pas besoin de la télécharger pour l'analyse).
Sortie : liste d'actions {debut, fin, impact, type, joueur, note, replays, reaction, titre, mot, legende}.
Secret : GEMINI_API_KEY.

  analyse.py <url_youtube>      -> affiche le JSON (test)
"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

API = "https://generativelanguage.googleapis.com/v1beta/models"
TYPES = ["dunk", "alley-oop", "contre", "trois_points", "crossover", "panier_decisif", "passe", "autre"]

PROMPT = """Tu es monteur vidéo pour « Le Lobby SPORT », un compte Instagram/TikTok français qui publie des edits courts (10-15 s) d'UNE action de sport, très soignés (ralentis, flashs, noir et blanc).

Regarde ce résumé de match et choisis les {n} actions les plus spectaculaires (celles qu'un fan partagerait). Pour chacune donne, en SECONDES depuis le début de la vidéo (nombre décimal, ex. 83.5) :
- "debut" : début de l'action en direct (2-4 s avant l'impact, quand l'action se lance) ;
- "fin" : fin de l'action en direct, avant la coupe vers un autre plan ;
- "impact" : l'instant précis du geste (ballon qui touche le cercle sur un dunk, main sur le ballon pour un contre, lâcher du tir pour un 3 pts, changement d'appui pour un crossover) ;
- "replays" : liste de [debut, fin] des ralentis/autres angles de CETTE action s'ils existent dans la vidéo, sinon [] ;
- "reaction" : [debut, fin] d'un gros plan du joueur ou du banc juste après, sinon null ;
- "type" : un de {types} ;
- "joueur" : nom usuel en France (ex. « Wemby », « LeBron ») ;
- "note" : spectacle sur 10 (10 = action de l'année) ;
- "titre" : titre en français, MAJUSCULES, 3 à 7 mots, accrocheur, style média sport FR (ex. « WEMBY DÉCOLLE AU-DESSUS DE TOUT LE MONDE ») ;
- "mot" : 1 ou 2 mots du titre à surligner (le plus fort) ;
- "legende" : description Instagram en français, 1 à 2 phrases courtes, ton direct, qui finit par une question au public.

N'invente rien : si tu n'es pas sûr du nom du joueur, décris-le (« le pivot des Spurs »). Ignore les plans de publicité, interviews et tableaux.
Réponds uniquement en JSON : {{"match": "équipe A vs équipe B", "actions": [ ... ]}}"""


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


def analyser(url, n=None):
    c = C.cfg(); n = n or c.get("actions_par_video", 2)
    body = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}},
                                    {"text": PROMPT.format(n=n, types=", ".join(TYPES))}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3,
                                 "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
    model = c.get("gemini_model", "gemini-flash-latest")
    for essai in range(4):
        code, j, _ = C.http("POST", f"{API}/{model}:generateContent", json.dumps(body).encode(),
                            {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=600)
        if code == 200: break
        print(f"Gemini {code} : {str(j)[:300]}")
        if code in (429, 500, 503): time.sleep(30 * (essai + 1)); continue
        raise RuntimeError(f"Gemini {code}")
    else: raise RuntimeError("Gemini indisponible (quota ?)")
    txt = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
    out = json.loads(re.sub(r"^```(?:json)?|```$", "", txt.strip()))
    out["actions"] = sorted((propre(a) for a in out.get("actions", [])), key=lambda a: -float(a.get("note", 0)))
    out["tokens"] = j.get("usageMetadata", {}).get("totalTokenCount")
    return out


if __name__ == "__main__":
    print(json.dumps(analyser(sys.argv[1]), ensure_ascii=False, indent=1))
