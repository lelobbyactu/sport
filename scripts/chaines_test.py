"""Évalue des chaînes YouTube candidates : abonnés, mises en ligne des 7 derniers jours, vues médianes (lecture seule, ~4 unités d'API par chaîne)."""
import os, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C, sourcing as S

rows, vus = [], set()
for h in [l.strip() for l in open(f"{C.ROOT}/tests/chaines.txt") if l.strip()]:
    code, j, _ = C.http("GET", f"{S.YT}/channels?part=id,snippet,statistics&forHandle={h.lstrip('@')}&key={S.KEY}")
    it = (j.get("items") or [None])[0] if code == 200 else None
    if not it or it["id"] in vus: print(f"-- {h} : introuvable ou doublon"); continue
    vus.add(it["id"])
    vids = S.rss(it["id"]); t = C.now()
    n7 = sum(1 for v in vids if (t - C.parse(v["publie"])).total_seconds() < 7 * 86400)
    st = S.stats([v["id"] for v in vids[:10]]); vues = [x["vues"] for x in st.values() if 60 <= x["duree_s"] <= 1200]
    rows.append((int(it["statistics"].get("subscriberCount", 0)), h, it["snippet"]["title"], it["snippet"].get("country", "?"), n7,
                 int(statistics.median(vues)) if vues else 0, len(vues)))
for r in sorted(rows, reverse=True):
    print(f"{r[1]:28} {r[2][:34]:34} pays={r[3]:3} abonnés={r[0]:>9} vidéos7j={r[4]:2} médiane_vues(1-20min)={r[5]:>9} (sur {r[6]})")
