#!/usr/bin/env python3
"""Le Lobby SPORT — outils du juge Claude (procédure complète : docs/juge-claude.md).

Le juge est une session Claude planifiée (pas d'API payante). Il ne pousse jamais sur main : il écrit sa décision dans
juge/inbox/<horodatage>.json sur SA branche claude/…, et le workflow juge.yml l'applique ici, sur main.

  juge.py dossier               -> JSON pour le juge : posts à juger (+ planches), retours d'Alix à digérer, calibrage
  juge.py appliquer <f.json>    -> applique une décision (verdicts, consignes, réglages) ; utilisé par relever
  juge.py relever               -> cherche les décisions non appliquées sur les branches claude/* et les applique
"""
import glob, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

VERDICTS = ("ok", "v2", "non")
CHAMPS_V2 = ("raison", "titre", "mot", "legende", "legende_complete", "impact", "direct_force", "replay", "reaction",
             "centre", "options", "plan", "ordre", "accroche")
CHAMPS_PLAN = ("type", "joueur", "note", "debut", "fin", "impact", "replay", "reaction", "effet", "effet_gemini", "pourquoi",
               "flash", "transition", "garder_reaction", "fr", "cadre", "cadrage", "cadrage_auto", "garder_phrase", "fin_coupe", "equipe")
FIN = "<!-- fin des consignes -->"


def chemins(pid):
    b = f"posts/{pid}/{pid}"
    return {k: f"{b}{s}" for k, s in (("video", ".mp4"), ("planche", "_planche.jpg"), ("source", "_source.jpg"),
                                      ("couverture", "_cover.jpg"), ("fiche", "_fiche.json")) if os.path.exists(f"{C.ROOT}/{b}{s}")}


# ---------- dossier ----------
def dossier():
    posts = C.load(C.POSTS, {"posts": []})["posts"]; j = C.load(C.JUGE, {}); par_id = {p["id"]: p for p in posts}
    a_juger = [{"id": p["id"], "titre": p["titre"], "legende": p["legende"], "v2_deja_faite": bool(p.get("v2")),
                "action": {k: p["action"].get(k) for k in ("type", "joueur", "note", "debut", "fin", "impact", "replay",
                                                            "reaction", "mot", "fr")},
                "montage": p.get("montage"), "source": p["source"], "fichiers": chemins(p["id"]),
                **({"format": p["format"], "plan": [{"i": i, **{k: a.get(k) for k in CHAMPS_PLAN if a.get(k) is not None}}
                                                     for i, a in enumerate(p["actions"])],
                    **({"accroche": p.get("accroche", 0)} if p["format"] == "bestof" else {})}
                   if p.get("format") in ("compil", "bestof") and p.get("actions") else {})}
               for p in posts if p["status"] == "a_juger"]
    retours = [{**r, "titre": par_id.get(r["post"], {}).get("titre"), "fichiers": chemins(r["post"]),
                "verdict_juge": (par_id.get(r["post"], {}).get("juge") or {}).get("verdict")}
               for r in C.load(C.RETOURS, {}).get("retours", []) if not r.get("traite")]
    calibrage = [{"id": p["id"], "juge": (p.get("juge") or {}).get("verdict"), "alix": p.get("decision"), "statut": p["status"]}
                 for p in posts[-30:] if p.get("juge")]
    print(json.dumps({"a_juger": a_juger, "retours_alix": retours, "calibrage": calibrage,
                      "rejets_auto_recents": j.get("rejets_auto", [])[-10:],
                      "reglages": C.load(C.REGLAGES, {}).get("reglages", {}),
                      "consignes": "memoire/consignes.md"}, ensure_ascii=False, indent=1))


# ---------- appliquer ----------
def borne(nom, v, defs):
    d = defs.get(nom)
    if not d: return None, f"réglage inconnu {nom}"
    if isinstance(d["valeur"], bool): return (v, None) if isinstance(v, bool) else (None, f"{nom} attend vrai/faux")
    try: v = float(v)
    except (TypeError, ValueError): return None, f"{nom} : valeur illisible"
    return min(max(v, d.get("min", v)), d.get("max", v)), None


def appliquer(dec, nom="manuel"):
    """Applique une décision du juge. Ne touche qu'aux posts encore « a_juger » : un clic d'Alix passe toujours avant."""
    t = C.iso(C.now()); journal = []; a_supprimer = []

    def f_posts(d):
        out = []
        for v in dec.get("verdicts", []):
            x = next((p for p in d["posts"] if p["id"] == v.get("id")), None)
            if not x or x["status"] != "a_juger" or v.get("verdict") not in VERDICTS: continue
            verdict = v["verdict"]
            if verdict == "v2" and x.get("v2"): verdict = "non"           # une seule V2, comme pour l'Actu
            x["juge"] = {"verdict": verdict, "raison": (v.get("raison") or "")[:400], "date": t, "decision": nom}
            if verdict == "ok":
                x["status"] = "a_valider"
                if v.get("legende"): x["legende"] = v["legende"][:2000]
            elif verdict == "v2":
                x["status"] = "v2_demandee"
                x["consignes_v2"] = {k: v["consignes_v2"][k] for k in CHAMPS_V2 if k in (v.get("consignes_v2") or {})}
                x["consignes_v2"].setdefault("raison", x["juge"]["raison"])
            else:
                x["status"] = "rejete_juge"; a_supprimer.append(x["id"])
            out.append((x["id"], verdict))
        return out
    faits = C.transact(C.POSTS, f_posts, f"juge: verdicts ({nom})")

    for pid in a_supprimer:                                          # vidéo supprimée, planches et fiche gardées
        f = f"{C.ROOT}/posts/{pid}/{pid}.mp4"
        if os.path.exists(f): os.remove(f)

    reg = C.load(C.REGLAGES, {})
    for k, v in (dec.get("reglages") or {}).items():
        val, err = borne(k, v, reg.get("reglages", {}))
        if err: journal.append(f"réglage refusé : {err}"); continue
        avant = reg["reglages"][k]["valeur"]
        if val != avant: reg["reglages"][k]["valeur"] = val; journal.append(f"réglage {k} : {avant} -> {val}")
    if any(l.startswith("réglage ") and "->" in l for l in journal): C.save(C.REGLAGES, reg)

    md = dec.get("consignes_md")
    if md:
        if FIN in md and 200 < len(md) < 20000: open(C.CONSIGNES, "w").write(md.rstrip() + "\n"); journal.append("consignes réécrites")
        else: journal.append("consignes refusées (marqueur de fin absent ou taille anormale)")
    C.commit(f"juge: mémoire et posts ({nom})", ["memoire", "posts"])

    ids = set(dec.get("retours_traites") or [])
    if ids:
        def f_ret(d):
            for r in d.get("retours", []):
                if r.get("id") in ids: r["traite"] = t
        C.transact(C.RETOURS, f_ret, f"juge: {len(ids)} retours digérés")

    def f_j(d):
        d.setdefault("verdicts", []).extend({"id": i, "verdict": v, "date": t} for i, v in faits)
        d["verdicts"] = d["verdicts"][-200:]
        d.setdefault("inbox_traites", []).append(nom); d["inbox_traites"] = d["inbox_traites"][-300:]
        if journal: d.setdefault("journal", []).extend(f"{t} {l}" for l in journal); d["journal"] = d["journal"][-100:]
    C.transact(C.JUGE, f_j, f"juge: {nom} appliqué")
    print(f"{nom} : {faits} {journal}")
    return faits


# ---------- relever (workflow juge.yml) ----------
def relever():
    C.sh("git fetch -q origin '+refs/heads/claude/*:refs/remotes/origin/claude/*'", check=False)
    refs = C.sh(["git", "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/claude"], check=False).split()
    deja = set(C.load(C.JUGE, {}).get("inbox_traites", [])); todo = {}
    for ref in refs:
        for f in C.sh(["git", "ls-tree", "--name-only", ref, "juge/inbox/"], check=False).split():
            n = os.path.basename(f)
            if n.endswith(".json") and n not in deja and n not in todo: todo[n] = (ref, f)
    v2 = False
    for n in sorted(todo):
        ref, f = todo[n]
        try: dec = json.loads(C.sh(["git", "show", f"{ref}:{f}"]))
        except Exception as e: print(f"{n} illisible : {e}"); dec = {}
        v2 |= any(v == "v2" for _, v in appliquer(dec, n))
    print(f"{len(todo)} décision(s) appliquée(s)")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh: fh.write(f"v2={'oui' if v2 else 'non'}\n")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "dossier"
    if cmd == "dossier": dossier()
    elif cmd == "appliquer": appliquer(json.load(open(sys.argv[2])), os.path.basename(sys.argv[2]))
    elif cmd == "relever": relever()
