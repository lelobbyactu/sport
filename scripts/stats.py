"""Le Lobby SPORT — exporte les stats Zernio (posts et abonnés) dans state/stats.json. Lecture seule chez Zernio, sans IA.

Lu par la revue des stats du mercredi et du dimanche (lelobbyactu/medias, docs/revue.md) : le compte Zernio du SPORT
est distinct de celui de l'Actu, et sa clé n'existe que dans les secrets de ce dépôt.

  python3 scripts/stats.py           # seulement si le dernier export a plus de 6 h
  python3 scripts/stats.py --force
"""
import datetime as dt, os, sys, urllib.parse
import common as C

ZR = "https://zernio.com/api/v1"
STATS = f"{C.ROOT}/state/stats.json"
AGE_MAX_H, JOURS = 6, 90
MESURES = ("views", "reach", "likes", "comments", "shares", "saves", "follows", "igReelsAvgWatchTime",
           "reelsSkipRate", "completionRate", "videoDurationSeconds", "lastUpdated")
DETAILS = ("retentionCurve", "impressionSources", "audienceCountries", "audienceTypes")


def lire(path, **params):
    code, j, _ = C.http("GET", f"{ZR}{path}?{urllib.parse.urlencode(params)}", None,
                        {"Authorization": f"Bearer {os.environ['ZERNIO_API_KEY'].strip()}"}, timeout=60)
    if code != 200: raise RuntimeError(f"Zernio {path} : HTTP {code} {str(j)[:200]}")
    return j

def fiche(p, ids):
    """Réduit un post Zernio à ce que la revue utilise ; `post` = id du post dans state/posts.json."""
    a = p.get("analytics") or {}
    return {"post": ids.get(p.get("latePostId")) or ids.get(p.get("_id")), "plateforme": p.get("platform"),
            "publie_utc": p.get("publishedAt"), "url": p.get("platformPostUrl"), "legende": (p.get("content") or "")[:120],
            **{k: a[k] for k in MESURES + DETAILS if a.get(k) is not None}}

def exporter():
    depuis = (C.now() - dt.timedelta(days=JOURS)).date().isoformat()
    ids = {p["zernio_id"]: p["id"] for p in C.load(C.POSTS, {"posts": []})["posts"] if p.get("zernio_id")}
    posts, page = [], 1
    while True:
        j = lire("/analytics", fromDate=depuis, limit=50, page=page, sortBy="date", order="desc")
        posts += [fiche(p, ids) for p in j.get("posts", [])]
        if page >= (j.get("pagination") or {}).get("pages", 1): break
        page += 1
    f = lire("/accounts/follower-stats", fromDate=depuis, granularity="daily")
    return {"maj_utc": C.iso(C.now()), "posts": posts, "abonnes": f.get("stats"),
            "comptes": [{k: a.get(k) for k in ("_id", "platform", "username", "currentFollowers", "growth")}
                        for a in f.get("accounts", [])]}

def main():
    maj = C.parse(C.load(STATS, {}).get("maj_utc"))
    if "--force" not in sys.argv and maj and C.now() - maj < dt.timedelta(hours=AGE_MAX_H):
        return print("stats récentes, rien à faire")
    data = exporter()
    def f(d): d.clear(); d.update(data)
    C.transact(STATS, f, f"stats: {len(data['posts'])} posts")
    print(f"{len(data['posts'])} posts, comptes : {data['comptes']}")

if __name__ == "__main__": main()
