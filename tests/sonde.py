import json, os, subprocess, concurrent.futures as F
Y = ["yt-dlp", "-4", "--no-warnings", "--cookies", "/tmp/ck.txt"]
def j(*a):
    r = subprocess.run(Y + list(a), capture_output=True, text=True)
    return json.loads(r.stdout or "{}")
Q = {"INSPI": ["leon marchand edit shorts", "swimming edit shorts viral", "michael phelps edit shorts", "swimming race emotional finish shorts", "natation edit shorts",
               "leon marchand crowd breath breaststroke shorts", "jason lezak relay 2008 shorts", "swimming comeback shorts insane finish"],
     "SRC": ["Léon Marchand public respiration brasse La Défense Arena ambiance", "Léon Marchand réaction public ambiance incroyable Paris 2024", "Léon Marchand famille parents réaction or olympique",
             "Léon Marchand marseillaise podium Paris 2024", "la France réagit Léon Marchand médaille d'or fan zone", "Léon Marchand 200 papillon France TV commentaire Alexandre Boyon", "Léon Marchand Club France ambiance", "Marchand 200m butterfly final Paris 2024 crowd"]}
def f(t):
    k, q = t
    return [(k, q, e) for e in j("--flat-playlist", "-J", f"ytsearch15:{q}").get("entries", []) or []]
vus = {}
with F.ThreadPoolExecutor(6) as ex:
    for L in ex.map(f, [(k, q) for k in Q for q in Q[k]]):
        for k, q, e in L: vus.setdefault((k, e["id"]), e)
for k in Q:
    L = [e for (kk, _), e in vus.items() if kk == k and (e.get("duration") or 999) <= (90 if k == "INSPI" else 900)]
    for e in sorted(L, key=lambda e: -(e.get("view_count") or 0))[:35]:
        print("RES", k, e["id"], int(e.get("duration") or 0), e.get("view_count"), e.get("channel"), "|", e.get("title"))
