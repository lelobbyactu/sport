#!/usr/bin/env python3
"""Le Lobby SPORT — sourcing sans IA (GitHub Actions, toutes les 30 min).

1. Nouvelles vidéos des chaînes suivies : flux RSS YouTube (gratuit, sans clé).
2. Vues, likes, durée : API YouTube Data, videos.list (1 unité pour 50 vidéos ; quota 10 000/jour).
3. Buzz : titres du top Reddit du jour (r/nba…) ; une vidéo qui parle du même joueur ou de la même équipe gagne des points.
4. Note sans IA = vitesse de vues (vues/heure, rapportée à la médiane de la chaîne) × poids de la chaîne × bonus Reddit
   × bonus FR (équipe d'un joueur français ou joueur français cité dans le titre : config.json equipes_fr / joueurs_fr).

Sortie : state/candidats.json {"videos": {id: {...}}, "chaines": {handle: channel_id}}.
Secret : YOUTUBE_API_KEY (facultatif : sans lui, note = fraîcheur seule).
"""
import math, os, re, statistics, sys, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

YT = "https://www.googleapis.com/youtube/v3"
KEY = os.environ.get("YOUTUBE_API_KEY", "")
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}
MOTS_VIDES = set("the and with from after vs at for his her their this that into over game games night full highlights highlight nba".split())


def channel_id(handle, cache):
    if handle in cache: return cache[handle]
    if not KEY: return None
    code, j, _ = C.http("GET", f"{YT}/channels?part=id&forHandle={handle.lstrip('@')}&key={KEY}")
    cid = (j.get("items") or [{}])[0].get("id") if code == 200 else None
    if cid: cache[handle] = cid
    else: print(f"chaîne introuvable : {handle} ({code})")
    return cid


def rss(cid):
    code, j, _ = C.http("GET", f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
    if code != 200 or "raw" not in j: print(f"RSS {cid} : {code}"); return []
    out = []
    for e in ET.fromstring(j["raw"]).findall("a:entry", NS):
        out.append({"id": e.findtext("yt:videoId", namespaces=NS), "titre": e.findtext("a:title", namespaces=NS),
                    "publie": e.findtext("a:published", namespaces=NS)})
    return out


def iso_duree(s):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m: return 0
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def stats(ids):
    out = {}
    for i in range(0, len(ids), 50):
        code, j, _ = C.http("GET", f"{YT}/videos?part=statistics,contentDetails,snippet&id={','.join(ids[i:i+50])}&key={KEY}")
        if code != 200: print("videos.list :", code, str(j)[:200]); continue
        for it in j.get("items", []):
            s = it.get("statistics", {})
            out[it["id"]] = {"vues": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                             "duree_s": iso_duree(it["contentDetails"].get("duration")),
                             "live": it["snippet"].get("liveBroadcastContent", "none") != "none"}
    return out


def reddit_titres(subs):
    titres = []
    for sub in subs:
        code, j, _ = C.http("GET", f"https://www.reddit.com/r/{sub}/top/.json?t=day&limit=50",
                            headers={"User-Agent": "lelobby-sport/1.0 (veille highlights)"})
        if code == 200 and isinstance(j, dict) and "data" in j:
            titres += [(c["data"]["title"], c["data"].get("score", 0)) for c in j["data"]["children"]]
            continue
        code, j, _ = C.http("GET", f"https://www.reddit.com/r/{sub}/top/.rss?t=day&limit=50")   # secours
        if code == 200 and "raw" in j:
            titres += [(t, 1000) for t in re.findall(r"<title>([^<]+)</title>", j["raw"])[1:]]
        else: print(f"Reddit r/{sub} indisponible ({code})")
    return titres


def noms(t):
    return {w.lower() for w in re.findall(r"[A-Z][A-Za-zÀ-ÿ'\-]{3,}", t or "")} - MOTS_VIDES


def bonus_fr(titre, c):
    """Ligne édito : public FR. Bonus si le titre cite un joueur français ou une équipe où il en joue (config.json)."""
    t = (titre or "").lower()
    b = [v for k, v in c.get("equipes_fr", {}).items() if re.search(rf"\b{re.escape(k.lower())}\b", t)]
    b += [c.get("bonus_joueur_fr_titre", 1.5) for n in c.get("joueurs_fr", []) if n.lower().split()[-1] in t]
    return max(b + [1.0])


def maj(data):
    c = C.cfg()
    vids, cache, t = data.setdefault("videos", {}), data.setdefault("chaines", {}), C.now()
    for ch in c["chaines"]:
        cid = channel_id(ch["handle"], cache)
        if not cid: continue
        filtre = re.compile(ch.get("filtre") or ".", re.I)
        for v in rss(cid):
            age = (t - C.parse(v["publie"])).total_seconds() / 3600
            if age > c["fraicheur_h"] or not filtre.search(v["titre"] or ""): continue
            x = vids.setdefault(v["id"], {"statut": "nouveau", "vu_utc": C.iso(t)})
            x.update(titre=v["titre"], publie=v["publie"], chaine=ch["handle"], sport=ch["sport"], poids=ch.get("poids", 1),
                     url=f"https://www.youtube.com/watch?v={v['id']}")
    frais = [k for k, x in vids.items() if x["statut"] == "nouveau"]
    if KEY and frais:
        for k, s in stats(frais).items(): vids[k].update(s)
    buzz = reddit_titres(c.get("subreddits", []))
    # vitesse de vues rapportée à la médiane de la chaîne
    def vitesse(x):
        h = max(0.5, (t - C.parse(x["publie"])).total_seconds() / 3600)
        return x.get("vues", 0) / h
    medianes = {}
    for x in vids.values(): medianes.setdefault(x["chaine"], []).append(vitesse(x))
    for k in frais:
        x = vids[k]
        if x.get("live") or not (c["duree_min_s"] <= x.get("duree_s", c["duree_min_s"]) <= c["duree_max_s"]):
            x["statut"] = "ecarte"; continue
        med = statistics.median(medianes[x["chaine"]]) or 1
        rel = vitesse(x) / med if KEY else 1.0
        n = noms(x["titre"]); r = sum(math.log10(10 + s) for tt, s in buzz if n & noms(tt))
        x["buzz_reddit"] = round(r, 1)
        x["bonus_fr"] = bonus_fr(x["titre"], c)
        age = (t - C.parse(x["publie"])).total_seconds() / 3600
        x["note"] = round(x["poids"] * (1 + math.log2(1 + rel)) * (1 + 0.15 * r) * (1 if age < 18 else 0.6) * x["bonus_fr"], 2)
    # ménage : 7 jours
    for k in [k for k, x in vids.items() if (t - C.parse(x["publie"])).days > 7]: vids.pop(k)
    top = sorted((x for x in vids.values() if x["statut"] == "nouveau"), key=lambda x: -x.get("note", 0))[:8]
    for x in top: print(f"{x.get('note', 0):5}  {x.get('vues', '?'):>8} vues  FR x{x.get('bonus_fr', 1)}  reddit {x.get('buzz_reddit', 0):4}  {x['titre']}")
    return len(frais)


def main():
    n = C.transact(C.CANDIDATS, maj, "sourcing: màj des candidats")
    print(f"{n} vidéos fraîches à noter")


if __name__ == "__main__":
    main()
