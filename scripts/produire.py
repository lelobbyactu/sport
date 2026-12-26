#!/usr/bin/env python3
"""Le Lobby SPORT — production sans Claude (GitHub Actions, 3 fois par jour).

Pour les meilleures vidéos du sourcing : Gemini choisit les actions -> yt-dlp télécharge -> montage ffmpeg
-> posts/<id>/ + state/posts.json (statut a_valider) -> bot.py envoyer les met sur Telegram.

  produire.py [--n 2] [--video ID_YOUTUBE]
"""
import argparse, datetime as dt, glob, json, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C, analyse, montage, bot, controle, compil, bestof, top50


def telecharger(url, dossier):
    """Télécharge la vidéo en 1080p max. YouTube bloque les serveurs : on passe par les cookies d'un compte jetable
    (secret YT_COOKIES) et deno pour le défi JS. Testé le 17/12/2026 depuis GitHub Actions : OK sans proxy."""
    cmd = ["yt-dlp", "-4", "-q", "--no-warnings", "--no-playlist", "-S", f"res:{C.cfg().get('source_hauteur_max', 1440)},tbr", "-f", "bv*+ba/b", "--merge-output-format", "mp4",
           "-o", f"{dossier}/src.%(ext)s", url]
    ck = os.environ.get("YT_COOKIES")
    if ck:
        open(f"{dossier}/cookies.txt", "w").write(ck.strip() + "\n"); cmd[1:1] = ["--cookies", f"{dossier}/cookies.txt"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    f = glob.glob(f"{dossier}/src.mp4")
    if r.returncode or not f:
        err = (r.stderr.strip().splitlines() or ["échec"])[-1][:300]
        raise RuntimeError("yt-dlp : " + err)
    try:
        w, h, fps = montage.probe(f[0]); br = controle.duree(f[0]) and os.path.getsize(f[0]) * 8 / controle.duree(f[0]) / 1e6
        print(f"  source téléchargée : {w}x{h} {fps:.0f} i/s, {br:.1f} Mb/s")
    except Exception: pass
    return f[0]


def prochain_numero(posts):
    return max([int(p["id"][:4]) for p in posts] + [0]) + 1


def statut_initial(c):
    """a_juger si le juge Claude est branché (config juge.actif), sinon directement à Alix comme avant."""
    return "a_juger" if c.get("juge", {}).get("actif") else "a_valider"


def legende(a, c, sport=None):
    """Légende Gemini + hashtags du sport de la vidéo (config hashtags_sport, sinon hashtags) + hashtag d'un joueur SEULEMENT s'il est dans l'action (consigne L2)."""
    tags = [c.get("hashtags_sport", {}).get(sport) or c.get("hashtags", "")]
    qui = f"{a.get('joueur', '')} {a.get('titre', '')}".lower()
    tags += [t for k, t in c.get("hashtags_joueurs", {}).items() if k.lower() in qui]
    return f"{a.get('legende', '').strip()}\n\n{' '.join(t for t in tags if t)}".strip()


def planches(src, a, out, meta, pid):
    """Images pour le juge Claude : l'edit (12 vues) et la source autour de l'action (24 vues, temps d'origine)."""
    base = f"{C.ROOT}/posts/{pid}/{pid}"
    try:
        controle.planche_edit(out, meta, f"{base}_planche.jpg")
        controle.planche_source(src, a, f"{base}_source.jpg")
    except Exception as e: print("planche ratée :", e)


def rejet_auto(vid, a, raison):
    """Garde-fou : l'action n'est ni montée ni montrée. Gardée dans state/juge.json pour que le juge en tire des consignes."""
    print(f"  REJET AUTO ({raison}) : {a.get('titre')}")
    def f(d):
        d.setdefault("rejets_auto", []).append({"video": vid, "titre": a.get("titre"), "type": a.get("type"),
                                                "impact": a.get("impact"), "raison": raison, "date": C.iso(C.now())})
        d["rejets_auto"] = d["rejets_auto"][-50:]
    C.transact(C.JUGE, f, f"production: rejet auto {vid}")


def resume_compil(actions):
    """Champ « action » d'un post compil : résumé pour le bot et le juge (le détail est dans « actions »)."""
    joueurs = []
    for a in actions:
        if a.get("joueur") and a["joueur"] not in joueurs: joueurs.append(a["joueur"])
    return {"type": "compil", "joueur": ", ".join(joueurs[:4]), "note": max((float(a.get("note", 0)) for a in actions), default=0),
            "fr": any(a.get("fr") for a in actions), "impact": actions[0]["impact"] if actions else 0}


def produire_compil(vid, x, c, apercu=None):
    """Format compil (config "format": "compil") : 1 post par vidéo, 4 à 6 actions, effet choisi par Gemini pour chacune."""
    print(f"\n== COMPIL {x['titre']} ({x['url']})")
    k = c.get("compil", {})
    res = compil.analyser(x["url"])
    acts = [a for a in res["actions"] if float(a.get("note", 0)) >= k.get("note_min_action", 6)]
    print(f"Gemini : {len(res['actions'])} actions, {len(acts)} au-dessus du seuil ({res.get('tokens')} tokens)")
    if len(acts) < k.get("actions_min", 4): return [], res
    tmp = tempfile.mkdtemp(prefix="dl_"); src = telecharger(x["url"], tmp); dsrc = controle.duree(src); ok = []
    for a in acts[: k.get("actions_max", 6)]:
        pb = controle.action_ok(a, dsrc)
        if pb: rejet_auto(vid, a, pb); continue
        if k.get("affiner", True):                         # 2e passe Gemini par action : impact et cadrage précis
            a = {**a, **analyse.affiner(src, a, dsrc)}
            if analyse.QUOTA_JOUR_EPUISE: raise analyse.QuotaJour("quota Gemini du jour épuisé pendant l'affinage")
            if a.get("visible") is False: rejet_auto(vid, a, "geste final pas visible (2e passe Gemini)"); continue
            pb = controle.action_ok(a, dsrc)
            if pb: rejet_auto(vid, a, pb); continue
        ok.append(a)
    if len(ok) < k.get("actions_min", 4):
        print(f"  seulement {len(ok)} actions valables : pas de compil"); return [], res
    plan = {"titre": res.get("titre") or x["titre"], "mot": res.get("mot", ""), "actions": compil.varier(ok)}
    if apercu:
        out = f"{apercu}/{vid}_compil.mp4"
        try: print("  aperçu :", out, compil.monter_compil(src, plan, out))
        except Exception as e: print("montage raté :", e)
        json.dump(plan, open(out.replace(".mp4", ".json"), "w"), ensure_ascii=False, indent=1)
        return [], res
    n = prochain_numero(C.load(C.POSTS, {"posts": []})["posts"])
    pid = f"{n:04d}-{C.now().astimezone(C.PARIS):%d_%m_%Y}-Sport"
    os.makedirs(f"{C.ROOT}/posts/{pid}", exist_ok=True)
    out = f"{C.ROOT}/posts/{pid}/{pid}.mp4"
    try:
        meta = compil.monter_compil(src, plan, out)
        pb = controle.video_ok(out, k.get("duree_min_s", 20) - 3, k.get("duree_max_s", 40) + 5)
    except Exception as e: pb = [f"montage raté : {str(e)[:200]}"]
    if pb:
        shutil.rmtree(f"{C.ROOT}/posts/{pid}", ignore_errors=True)
        rejet_auto(vid, {"titre": plan["titre"], "type": "compil", "impact": 0}, " ; ".join(pb)); return [], res
    planches_compil(src, plan["actions"], out, meta, pid)
    post = {"id": pid, "status": statut_initial(c), "format": "compil", "titre": plan["titre"], "mot": plan["mot"],
            "legende": legende({"legende": res.get("legende", ""), "joueur": " ".join(a.get("joueur") or "" for a in ok),
                                "titre": plan["titre"]}, c, x.get("sport")),
            "action": resume_compil(plan["actions"]), "actions": plan["actions"], "montage": meta,
            "source": {"id": vid, "titre": x["titre"], "url": x["url"], "chaine": x["chaine"]},
            "cree_utc": C.iso(C.now()), "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"]))}
    json.dump(post, open(f"{C.ROOT}/posts/{pid}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
    print(f"  -> {pid} : compil {len(plan['actions'])} actions, effets {meta['effets']} ({meta['duree']} s)")
    return [post], res


def planches_compil(src, actions, out, meta, pid):
    base = f"{C.ROOT}/posts/{pid}/{pid}"
    try:
        controle.planche_edit(out, meta, f"{base}_planche.jpg", n=16)
        controle.planche_source_compil(src, actions, f"{base}_source.jpg")
    except Exception as e: print("planche ratée :", e)


def produire_bestof(vid, x, c, apercu=None):
    """Format best-of (config "format": "bestof", choix d'Alix du 20/12) : 1 post par vidéo, accroche au ralenti x0,65,
    actions en direct, phrase du commentateur gardée, fondus courts."""
    print(f"\n== BEST-OF {x['titre']} ({x['url']})")
    k = c.get("bestof", {})
    res = bestof.analyser(x["url"]); acts = res["actions"]
    print(f"Gemini : {len(acts)} actions, accroche = {res['accroche']} ({res.get('tokens')} tokens)")
    print(json.dumps({k: res.get(k) for k in ("titre", "mot", "legende", "accroche", "actions")}, ensure_ascii=False))
    if len(acts) < k.get("actions_min", 4): return [], res
    tmp = tempfile.mkdtemp(prefix="dl_"); src = telecharger(x["url"], tmp); dsrc = controle.duree(src); ok = []
    phare = acts[res["accroche"]] if acts else None
    for a in acts[: k.get("actions_max", 7)]:
        pb = controle.action_ok(a, dsrc)
        if pb: rejet_auto(vid, a, pb); continue
        if k.get("affiner", True):                     # 2e passe : impact et cadrage précis (le 4:5 suit l'action)
            if ok: time.sleep(k.get("pause_affinage_s", 15))      # palier gratuit : quelques requêtes par minute
            fin0 = a["fin"]; a2 = dict(analyse.affiner(src, dict(a), dsrc))
            if analyse.QUOTA_JOUR_EPUISE: raise analyse.QuotaJour("quota Gemini du jour épuisé pendant l'affinage")
            a2["fin"] = max(a2.get("fin", fin0), fin0)
            if a2.get("visible") is False: rejet_auto(vid, a, "geste pas visible (2e passe Gemini)"); continue
            if a is phare: phare = a2
            a = a2
        ok.append(a)
    if len(ok) < k.get("actions_min_apres_controle", 3): print(f"  seulement {len(ok)} actions valables"); return [], res
    plan = {"titre": res.get("titre") or x["titre"], "mot": res.get("mot", ""), "actions": ok,
            "accroche": next((i for i, a in enumerate(ok) if a is phare), 0)}
    if apercu:
        out = f"{apercu}/{vid}_bestof.mp4"
        try: print("  aperçu :", out, json.dumps(bestof.monter_bestof(src, plan, out), ensure_ascii=False))
        except Exception as e: print("montage raté :", e)
        json.dump({**plan, "legende": res.get("legende")}, open(out.replace(".mp4", ".json"), "w"), ensure_ascii=False, indent=1)
        return [], res
    n = prochain_numero(C.load(C.POSTS, {"posts": []})["posts"])
    pid = f"{n:04d}-{C.now().astimezone(C.PARIS):%d_%m_%Y}-Sport"
    os.makedirs(f"{C.ROOT}/posts/{pid}", exist_ok=True); out = f"{C.ROOT}/posts/{pid}/{pid}.mp4"
    try:
        meta = bestof.monter_bestof(src, plan, out)
        pb = controle.video_ok(out, k.get("duree_min_s", 20) - 5, k.get("duree_max_s", 40) + 10)
    except Exception as e: pb = [f"montage raté : {str(e)[:200]}"]
    if pb:
        shutil.rmtree(f"{C.ROOT}/posts/{pid}", ignore_errors=True)
        rejet_auto(vid, {"titre": plan["titre"], "type": "bestof", "impact": 0}, " ; ".join(pb)); return [], res
    planches_compil(src, ok, out, meta, pid)
    post = {"id": pid, "status": statut_initial(c), "format": "bestof", "titre": plan["titre"], "mot": plan["mot"],
            "legende": legende({"legende": res.get("legende", ""), "joueur": " ".join(a.get("joueur") or "" for a in ok),
                                "titre": plan["titre"]}, c, x.get("sport")),
            "action": {**resume_compil(ok), "type": "bestof"}, "actions": ok, "accroche": plan["accroche"], "montage": meta,
            "source": {"id": vid, "titre": x["titre"], "url": x["url"], "chaine": x["chaine"]},
            "cree_utc": C.iso(C.now()), "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"]))}
    json.dump(post, open(f"{C.ROOT}/posts/{pid}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
    print(f"  -> {pid} : best-of {len(ok)} actions ({meta['duree']} s)")
    return [post], res


EN_ATTENTE = ("a_juger", "v2_demandee", "a_valider")


def prochain_moment():
    """Série Top 50 : un numéro est pris quand il est publié, ou validé par Alix et en attente de son créneau (2 posts par jour,
    22/12). Moment = le plus petit rang libre qui a un titre (3 lignes). Tant qu'un montage attend la décision d'Alix, on ne
    produit rien ; refusé ou expiré, le même rang est refait."""
    ms = C.load(f"{C.ROOT}/state/top50.json", {"moments": []})["moments"]
    posts = [p for p in C.load(C.POSTS, {"posts": []})["posts"] if p.get("top50")]
    attente = sorted(p["top50"]["rang"] for p in posts if p["status"] in EN_ATTENTE)
    if attente: print(f"série Top 50 : le n°{attente[0]} {'attend le juge Claude' if C.auto() else 'attend ta décision sur Telegram'}, rien à produire"); return None
    pris = {p["top50"]["rang"] for p in posts if p["status"] in ("valide", "manuel")}
    stock = sum(p["status"] == "valide" for p in posts)
    if C.auto() and stock >= C.cfg()["auto"].get("stock_max", 2): print(f"série Top 50 : {stock} vidéos prêtes d'avance, rien à produire"); return None
    return next((m for m in sorted(ms, key=lambda m: m["rang"])
                 if m.get("statut") != "publie" and m["rang"] not in pris and m.get("titre")), None)


def deposer_source(src, pid):
    """Vidéo d'origine pour le monteur Claude (YouTube lui est fermé) : branche source-du-jour, réécrite à chaque montage, en morceaux
    de 90 Mo (limite de GitHub). Un échec ne bloque pas la production : le juge peut encore dire ok ou non."""
    depot, jeton = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not (depot and jeton): return
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/{pid}")
        r = subprocess.run(f'split -b 90m "{src}" "{d}/{pid}/src.mp4." && cd "{d}" && git init -q && git config user.name lobby-sport-bot '
                           '&& git config user.email bot@users.noreply.github.com && git add -A && git commit -qm "source du jour" '
                           '&& git push -qf "https://x-access-token:$GH_TOKEN@github.com/$GITHUB_REPOSITORY.git" HEAD:refs/heads/source-du-jour',
                           shell=True, capture_output=True, text=True)
    print("  source déposée pour le monteur" if not r.returncode else "source non déposée : " + r.stderr.replace(jeton, "***")[-300:])


def compter_echec(m):
    """Mode auto : au 2e montage raté d'un moment, il passe en fin de liste et les suivants avancent d'un cran, pour ne pas bloquer
    la série. Rien ne bouge si un numéro plus loin est déjà monté : son rang est incrusté dans la vidéo."""
    plus_loin = any(p.get("top50") and p["top50"]["rang"] > m["rang"] and p["status"] in (*EN_ATTENTE, "valide", "manuel")
                    for p in C.load(C.POSTS, {"posts": []})["posts"])
    def f(d):
        x = next((x for x in d["moments"] if x["url"] == m["url"] and x.get("statut") != "publie"), None)
        if not x: return
        x["echecs"] = x.get("echecs", 0) + 1
        if x["echecs"] < 2 or plus_loin: return
        for y in d["moments"]:
            if y["rang"] > x["rang"]: y["rang"] -= 1
        x["rang"] = len(d["moments"]); x["echecs"] = 0
        d["moments"].sort(key=lambda y: y["rang"]); print(f"  -> repoussé en fin de liste (n°{x['rang']})")
    C.transact(f"{C.ROOT}/state/top50.json", f, f"production: Top 50 #{m['rang']} montage raté")


def produire_top50(c):
    """Format top50 (config "format": "top50", choix d'Alix du 21/12/2026) : 1 clip de 40 s à 1 min 10 par moment de la série,
    template Top 50 (bandeau, numéro /50, titre qui part en pop à 2,5 s), séquences choisies par Gemini sur la vidéo FR du moment."""
    m = prochain_moment()
    if not m: return print("série Top 50 : rien à produire")
    print(f"\n== TOP 50 #{m['rang']} {m['moment']} ({m['url']})")
    n = prochain_numero(C.load(C.POSTS, {"posts": []})["posts"])
    pid = f"{n:04d}-{C.now().astimezone(C.PARIS):%d_%m_%Y}-Sport"; dossier = f"{C.ROOT}/posts/{pid}"; os.makedirs(dossier, exist_ok=True)
    try:
        out, seqs, meta, tokens, src = top50.produire(m, dossier)
        os.replace(out, f"{dossier}/{pid}.mp4"); os.replace(out.replace(".mp4", "_cover.jpg"), f"{dossier}/{pid}_cover.jpg"); out = f"{dossier}/{pid}.mp4"
        pb = controle.video_ok(out, top50.DMIN - 3, top50.DMAX + 5)
    except analyse.QuotaJour: shutil.rmtree(dossier, ignore_errors=True); raise
    except Exception as e: pb = [f"montage raté : {str(e)[:250]}"]
    if pb:
        shutil.rmtree(dossier, ignore_errors=True); err = " ; ".join(pb)
        if "yt-dlp" in err and ("Sign in" in err or "cookies" in err):
            bot.alerter(f"cookies {C.now():%Y-%m-%d}", "⚠️ SPORT : les cookies YouTube ne marchent plus. Réexporte-les depuis youtube.com (compte jetable) et "
                        "remplace le secret YT_COOKIES : https://github.com/lelobbyactu/sport/settings/secrets/actions/YT_COOKIES")
        elif not C.auto(): bot.say(f"⚠️ SPORT Top 50 #{m['rang']} : {err}")     # en auto : repris au passage suivant, alerte au créneau si rien n'est prêt
        if C.auto(): compter_echec(m)
        raise RuntimeError(" ; ".join(pb))
    planches_compil(src, seqs, out, meta, pid)
    if C.auto(): deposer_source(src, pid)
    titre = " ".join(m["titre"]); mot = m["titre"][m.get("hl", 1)]
    legende_ = f"N°{m['rang']}/50 des moments marquants du sport français : {m['moment']} ({m['date']}). C'est quoi ton moment préféré ?\n\n{c.get('hashtags_top50', c.get('hashtags', ''))}"
    post = {"id": pid, "status": "a_juger" if C.auto() else "a_valider", "format": "top50", "titre": titre, "mot": mot, "legende": legende_,
            "action": {"type": "top50", "joueur": "", "note": 10, "fr": True, "impact": seqs[0]["impact"]}, "actions": seqs, "accroche": None,
            "montage": meta, "source": {"id": m["url"].split("v=")[-1], "titre": m["moment"], "url": m["url"], "chaine": "top50"},
            "top50": {"rang": m["rang"]}, "cree_utc": C.iso(C.now()), "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"] * 3))}
    json.dump(post, open(f"{dossier}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
    C.commit(f"production: Top 50 #{m['rang']}", ["posts"])
    C.transact(C.POSTS, lambda d: d.setdefault("posts", []).append(post), f"production: Top 50 #{m['rang']} {'a_juger' if C.auto() else 'a_valider'}")
    def marque(d):
        for x in d["moments"]:
            if x["rang"] == m["rang"]: x["post"] = pid        # statut « publie » posé par bot.py à la publication
    C.transact(f"{C.ROOT}/state/top50.json", marque, f"production: Top 50 #{m['rang']} en attente")
    print(f"  -> {pid} : Top 50 #{m['rang']} ({meta['duree']} s, {len(seqs)} séquences)")


def produire_video(vid, x, c, apercu=None):
    if c.get("format") == "bestof": return produire_bestof(vid, x, c, apercu)
    if c.get("format") == "compil": return produire_compil(vid, x, c, apercu)
    print(f"\n== {x['titre']} ({x['url']})")
    res = analyse.analyser(x["url"])
    actions = [a for a in res["actions"] if a.get("note_eff", float(a.get("note", 0))) >= c["note_min_action"]][: c["actions_par_video"]]
    print(f"Gemini : {len(res['actions'])} actions, {len(actions)} retenues ({res.get('tokens')} tokens)")
    if not actions: return [], res
    tmp = tempfile.mkdtemp(prefix="dl_"); src = telecharger(x["url"], tmp)
    dsrc = controle.duree(src); faits = []
    for a in actions:
        pb = controle.action_ok(a, dsrc)                  # garde-fou gratuit AVANT la 2e passe Gemini (économise le quota)
        if pb: rejet_auto(vid, a, pb); continue
        a = analyse.affiner(src, a, dsrc)                 # 2e passe Gemini : impact, plan, replay, cadrage précis
        if a.get("visible") is False: rejet_auto(vid, a, "geste final pas visible (2e passe Gemini)"); continue
        pb = controle.action_ok(a, dsrc)
        if pb: rejet_auto(vid, a, pb); continue
        if apercu:
            out = f"{apercu}/{vid}_{a['type']}_{a['impact']:.0f}.mp4"
            try: print("  aperçu :", out, montage.monter(src, a, out))
            except Exception as e: print("montage raté :", e)
            json.dump(a, open(out.replace(".mp4", ".json"), "w"), ensure_ascii=False, indent=1)
            continue
        n = prochain_numero(C.load(C.POSTS, {"posts": []})["posts"]) + len(faits)
        pid = f"{n:04d}-{C.now().astimezone(C.PARIS):%d_%m_%Y}-Sport"
        os.makedirs(f"{C.ROOT}/posts/{pid}", exist_ok=True)
        out = f"{C.ROOT}/posts/{pid}/{pid}.mp4"
        try: meta = montage.monter(src, a, out)
        except Exception as e: print("montage raté :", e); continue
        pb = controle.video_ok(out)
        if pb:
            shutil.rmtree(f"{C.ROOT}/posts/{pid}", ignore_errors=True); rejet_auto(vid, a, " ; ".join(pb)); continue
        planches(src, a, out, meta, pid)
        post = {"id": pid, "status": statut_initial(c), "titre": a["titre"], "legende": legende(a, c, x.get("sport")), "action": a,
                "montage": meta, "source": {"id": vid, "titre": x["titre"], "url": x["url"], "chaine": x["chaine"]},
                "cree_utc": C.iso(C.now()), "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"]))}
        json.dump(post, open(f"{C.ROOT}/posts/{pid}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
        faits.append(post); print(f"  -> {pid} : {a['type']} {a.get('joueur')} {a.get('note')}/10 ({meta['duree']} s)")
    return faits, res


# ---------- V2 demandée par le juge Claude (aucun appel Gemini : le juge donne les corrections) ----------
CHAMPS_V2 = ("titre", "mot", "legende", "impact", "direct_force", "replay", "reaction", "centre", "options", "plan", "ordre")


def v2_compil(x, cons, src, c):
    """V2 d'une compil : le juge corrige le plan (effets, transitions, instants, ordre, actions retirées), on remonte."""
    acts = compil.appliquer_corrections(x["actions"], cons)
    if len(acts) < 3: raise RuntimeError(f"plus que {len(acts)} actions après corrections")
    plan = {"titre": cons.get("titre") or x["titre"], "mot": cons.get("mot") or x.get("mot", ""), "actions": acts}
    out = f"{C.ROOT}/posts/{x['id']}/{x['id']}.mp4"
    meta = compil.monter_compil(src, plan, out); k = c.get("compil", {})
    pb = "; ".join(controle.video_ok(out, k.get("duree_min_s", 20) - 3, k.get("duree_max_s", 40) + 5)) or None
    if not pb: planches_compil(src, acts, out, meta, x["id"])
    return plan, meta, pb


def v2_bestof(x, cons, src, c):
    """V2 d'un best-of : le juge corrige les instants, retire ou réordonne des actions, change l'accroche ; on remonte."""
    k = c.get("bestof", {})
    acts, acc = bestof.appliquer_corrections(x["actions"], x.get("accroche", 0), cons)
    if len(acts) < k.get("actions_min_apres_controle", 3): raise RuntimeError(f"plus que {len(acts)} actions après corrections")
    dsrc = controle.duree(src)
    for a in acts:
        pb = controle.action_ok(a, dsrc)
        if pb: raise RuntimeError(f"action « {a.get('joueur') or a.get('type')} » : {pb}")
    plan = {"titre": cons.get("titre") or x["titre"], "mot": cons.get("mot") or x.get("mot", ""), "actions": acts, "accroche": acc}
    os.makedirs(f"{C.ROOT}/posts/{x['id']}", exist_ok=True); out = f"{C.ROOT}/posts/{x['id']}/{x['id']}.mp4"
    meta = bestof.monter_bestof(src, plan, out)
    pb = "; ".join(controle.video_ok(out, k.get("duree_min_s", 20) - 5, k.get("duree_max_s", 40) + 10)) or None
    if not pb: planches_compil(src, acts, out, meta, x["id"])
    return plan, meta, pb


def v2_top50(x, cons, src, c):
    """Remontage d'un Top 50 avec les séquences déjà choisies (aucun appel Gemini)."""
    rang = x["top50"]["rang"]
    m = next(m for m in C.load(f"{C.ROOT}/state/top50.json", {"moments": []})["moments"] if m["rang"] == rang)
    seqs, _ = bestof.appliquer_corrections(x["actions"], 0, cons)
    dossier = f"{C.ROOT}/posts/{x['id']}"; os.makedirs(dossier, exist_ok=True); out = f"{dossier}/{x['id']}.mp4"
    meta = top50.monter(src, m, seqs, out)
    pb = "; ".join(controle.video_ok(out, top50.DMIN - 3, top50.DMAX + 5)) or None
    if not pb: planches_compil(src, seqs, out, meta, x["id"])
    return {"actions": seqs, "titre": x["titre"], "mot": x.get("mot", "")}, meta, pb


def appliquer_v2(action, cons):
    a = {**action}
    for k in CHAMPS_V2:
        if cons.get(k) is not None: a[k] = cons[k]
    if cons.get("replay") is False: a["replay"] = None
    if cons.get("reaction") is False: a["reaction"] = None
    return a


def produire_v2(c):
    posts = [p for p in C.load(C.POSTS, {"posts": []})["posts"] if p["status"] == "v2_demandee"]
    if not posts: return print("aucune V2 demandée")
    sources = {}
    for x in posts:
        pid, cons = x["id"], x.get("consignes_v2") or {}
        print(f"\n== V2 {pid} : {cons.get('raison', '')}")
        try:
            if x["source"]["id"] not in sources:
                sources[x["source"]["id"]] = telecharger(x["source"]["url"], tempfile.mkdtemp(prefix="dl_"))
            src = sources[x["source"]["id"]]
            if x.get("format") in ("compil", "bestof", "top50"):
                bo = x["format"] == "bestof"
                plan, meta, pb = {"compil": v2_compil, "bestof": v2_bestof, "top50": v2_top50}[x["format"]](x, cons, src, c)
                if not pb:
                    champs = {"status": "a_juger" if x["format"] == "top50" and C.auto() else "a_valider", "v2": True, "actions": plan["actions"],
                              "action": x["action"] if x["format"] == "top50" else {**resume_compil(plan["actions"]), **({"type": "bestof"} if bo else {})},
                              **({"accroche": plan["accroche"]} if bo else {}),
                              "montage": meta, "titre": plan["titre"], "mot": plan["mot"],
                              "legende": cons.get("legende_complete") or x["legende"], "telegram_msg": None,
                              "cree_utc": C.iso(C.now()), "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"] * (3 if x["format"] == "top50" else 1)))}
                    json.dump({**x, **champs}, open(f"{C.ROOT}/posts/{pid}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
                    C.commit(f"production: V2 {pid}", ["posts"])
                    C.transact(C.POSTS, lambda d: next(p for p in d["posts"] if p["id"] == pid).update(champs), f"production: V2 {pid} prête")
                    print(f"  -> V2 {x['format']} {pid} prête ({meta['duree']} s)"); continue
                raise RuntimeError(pb)
            a = appliquer_v2(x["action"], cons)
            pb = controle.action_ok(a, controle.duree(src))
            out = f"{C.ROOT}/posts/{pid}/{pid}.mp4"
            if not pb:
                meta = montage.monter(src, a, out); pb = "; ".join(controle.video_ok(out)) or None
        except Exception as e: pb = f"V2 ratée : {str(e)[:200]}"
        if pb:
            print("  V2 rejetée :", pb)
            C.transact(C.POSTS, lambda d: next(p for p in d["posts"] if p["id"] == pid).update(status="rejete", rejet=pb),
                       f"production: V2 {pid} rejetée")
            continue
        planches(src, a, out, meta, pid)
        champs = {"status": "a_valider", "v2": True, "action": a, "montage": meta, "titre": a["titre"],
                  "legende": cons.get("legende_complete") or (legende(a, c) if cons.get("legende") else x["legende"]),
                  "telegram_msg": None, "cree_utc": C.iso(C.now()),
                  "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"]))}
        fiche = {**x, **champs}
        json.dump(fiche, open(f"{C.ROOT}/posts/{pid}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
        C.commit(f"production: V2 {pid}", ["posts"])
        C.transact(C.POSTS, lambda d: next(p for p in d["posts"] if p["id"] == pid).update(champs), f"production: V2 {pid} prête")
        print(f"  -> V2 {pid} prête ({meta['duree']} s)")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int); ap.add_argument("--video")
    ap.add_argument("--v2", action="store_true", help="remonte les posts dont le juge a demandé une V2, puis les envoie")
    ap.add_argument("--apercu", help="dossier : monte la vidéo --video sans rien publier ni enregistrer (test de réglages)")
    o = ap.parse_args(); c = C.cfg()
    if o.v2:
        produire_v2(c); return bot.envoyer()
    vids = C.load(C.CANDIDATS, {"videos": {}})["videos"]
    if o.apercu:
        os.makedirs(o.apercu, exist_ok=True)
        x = vids.get(o.video) or {"titre": o.video, "url": f"https://www.youtube.com/watch?v={o.video}", "chaine": "manuel"}
        return produire_video(o.video, x, c, apercu=o.apercu)
    if o.video:
        todo = [(o.video, vids.get(o.video) or {"titre": o.video, "url": f"https://www.youtube.com/watch?v={o.video}", "chaine": "manuel"})]
    else:
        todo = sorted(((k, v) for k, v in vids.items() if v["statut"] == "nouveau" and "note" in v), key=lambda kv: -kv[1]["note"])
        todo = todo[: o.n or c["videos_par_session"]]
    if not o.video: produire_v2(c)                      # V2 en attente (si juge.yml ne les a pas déjà faites)
    if c.get("format") == "top50" and not o.video:     # série Top 50 : 1 moment par session, la veille YouTube n'est pas utilisée
        try: produire_top50(c)
        except analyse.QuotaJour as e: print(f"{e} : le moment reste à faire pour la prochaine session")
        except Exception as e: print("ERREUR :", e)
        return bot.envoyer()
    if not todo: return print("rien à produire")
    for vid, x in todo:
        if analyse.QUOTA_JOUR_EPUISE: print("quota Gemini du jour épuisé : fin de la session"); break
        try:
            faits, res = produire_video(vid, x, c); statut = "produit" if faits else "sans_action"; err = None
        except analyse.QuotaJour as e:
            print(f"{e} : « {x['titre']} » reste en attente pour la prochaine session"); break
        except Exception as e:
            faits, res, statut, err = [], {}, "erreur", str(e)[:300]; print("ERREUR :", err)
            if "yt-dlp" in err:
                cookies = "Sign in" in err or "cookies" in err
                bot.say("⚠️ SPORT : les cookies YouTube ont expiré. Réexporte-les (compte jetable) et mets à jour le secret YT_COOKIES." if cookies
                        else f"⚠️ SPORT : téléchargement YouTube raté pour « {x['titre']} »\n{err}")
        if faits:
            C.commit(f"production: {len(faits)} posts", ["posts"])
            def ajout(d): d.setdefault("posts", []).extend(faits)
            C.transact(C.POSTS, ajout, f"production: +{len(faits)} {statut_initial(c)}")
        if vid in vids:
            def marque(d):
                if vid in d.get("videos", {}):
                    d["videos"][vid].update(statut=statut, erreur=err, actions=[{k: a.get(k) for k in ("type", "joueur", "note", "impact")}
                                                                                 for a in res.get("actions", [])])
            C.transact(C.CANDIDATS, marque, f"production: {vid} {statut}")
    bot.envoyer()


if __name__ == "__main__":
    main()
