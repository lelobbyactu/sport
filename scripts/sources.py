#!/usr/bin/env python3
"""Le Lobby SPORT — choisir la source la plus nette pour un match (décision d'Alix, 20/12/2026).

Un best-of recadre en 4:5 : la qualité de la source décide de la netteté. Avant d'analyser une vidéo, on cherche les autres
résumés du même match, on lit leurs formats (yt-dlp -J, sans téléchargement) et on garde celui qui a le meilleur débit vidéo
à résolution utile. Gemini analyse ensuite CETTE vidéo : les temps des actions sont toujours ceux de la vidéo montée.

  sources.py "France Afrique du Sud 40-34 résumé Championnat des nations"     (test : affiche le classement, aucun Gemini)
"""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

DUREE_MIN, DUREE_MAX = 240, 1500        # un résumé de match : 4 à 25 min (pas un short, pas un match entier)


def yt(args, cookies=True, timeout=120):
    cmd = ["yt-dlp", "-4", "-q", "--no-warnings", "--no-playlist"]
    ck = os.environ.get("YT_COOKIES")
    if cookies and ck:
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False); f.write(ck.strip() + "\n"); f.close()
        cmd += ["--cookies", f.name]
    r = subprocess.run(cmd + args, capture_output=True, text=True, timeout=timeout)
    return r.stdout


def infos(url):
    out = yt(["-J", "--skip-download", url])
    try: return json.loads(out)
    except json.JSONDecodeError: return None


def note(i, hauteur_max=1440):
    """Débit vidéo (kb/s) du meilleur format ≤ hauteur_max, pondéré par la hauteur (1080p à 4 Mb/s > 720p à 4 Mb/s)."""
    fm = [f for f in i.get("formats", []) if f.get("vcodec") not in (None, "none") and (f.get("height") or 0) <= hauteur_max]
    if not fm: return 0.0, None
    b = max(fm, key=lambda f: (f.get("tbr") or 0))
    return float(b.get("tbr") or 0) * min(1.0, (b.get("height") or 0) / 1080), b


def candidats(requete, n=8):
    out = yt(["--flat-playlist", "--print", "%(id)s|%(duration)s|%(channel)s|%(title)s", f"ytsearch{n}:{requete}"], cookies=False)
    res = []
    for l in out.splitlines():
        p = l.split("|", 3)
        if len(p) == 4 and p[1].replace(".", "").isdigit() and DUREE_MIN <= float(p[1]) <= DUREE_MAX:
            res.append({"id": p[0], "duree": float(p[1]), "chaine": p[2], "titre": p[3], "url": f"https://www.youtube.com/watch?v={p[0]}"})
    return res


def classer(requete, url_origine=None, hauteur_max=1440):
    """Classe l'original et les résumés trouvés par la recherche. Renvoie la liste triée (meilleure note d'abord)."""
    vus, lst = set(), []
    base = [{"url": url_origine, "id": url_origine.split("v=")[-1], "titre": "(source d'origine)", "chaine": "", "duree": 0}] if url_origine else []
    for c in base + candidats(requete):
        if c["id"] in vus: continue
        vus.add(c["id"]); i = infos(c["url"])
        if not i: continue
        n, f = note(i, hauteur_max)
        c.update(titre=i.get("title", c["titre"]), chaine=i.get("channel", c["chaine"]), duree=i.get("duration", c["duree"]),
                 note=round(n), format=f and f"{f.get('width')}x{f.get('height')} {f.get('vcodec', '')[:4]} {f.get('tbr', 0):.0f} kb/s")
        lst.append(c)
    return sorted(lst, key=lambda c: -c["note"])


def meilleure(requete, url_origine, marge=1.3):
    """On quitte la source d'origine seulement si une autre est nettement meilleure (marge x1,3 sur la note)."""
    lst = classer(requete, url_origine)
    for c in lst: print(f"  source {c['note']:>5} · {c['format']} · {c['chaine']} · {c['titre'][:70]} ({c['duree']:.0f} s)")
    if not lst: return url_origine
    orig = next((c for c in lst if c["url"] == url_origine), None)
    top = lst[0]
    if orig and top["note"] < orig["note"] * marge: return url_origine
    return top["url"]


if __name__ == "__main__":
    for c in classer(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None):
        print(f"{c['note']:>5} · {c['format']} · {c['chaine']} · {c['titre'][:80]} · {c['duree']:.0f} s · {c['url']}")
