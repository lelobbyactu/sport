#!/usr/bin/env python3
"""Le Lobby SPORT — production sans Claude (GitHub Actions, 3 fois par jour).

Pour les meilleures vidéos du sourcing : Gemini choisit les actions -> yt-dlp télécharge -> montage ffmpeg
-> posts/<id>/ + state/posts.json (statut a_valider) -> bot.py envoyer les met sur Telegram.

  produire.py [--n 2] [--video ID_YOUTUBE]
"""
import argparse, datetime as dt, glob, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C, analyse, montage, bot


def telecharger(url, dossier):
    """Télécharge la vidéo en 1080p max. YouTube bloque les serveurs : on passe par les cookies d'un compte jetable
    (secret YT_COOKIES) et deno pour le défi JS. Testé le 17/12/2026 depuis GitHub Actions : OK sans proxy."""
    cmd = ["yt-dlp", "-q", "--no-warnings", "--no-playlist", "-f", "bv*[height<=1080]+ba/b", "--merge-output-format", "mp4",
           "-o", f"{dossier}/src.%(ext)s", url]
    ck = os.environ.get("YT_COOKIES")
    if ck:
        open(f"{dossier}/cookies.txt", "w").write(ck.strip() + "\n"); cmd[1:1] = ["--cookies", f"{dossier}/cookies.txt"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    f = glob.glob(f"{dossier}/src.mp4")
    if r.returncode or not f:
        err = (r.stderr.strip().splitlines() or ["échec"])[-1][:300]
        raise RuntimeError("yt-dlp : " + err)
    return f[0]


def prochain_numero(posts):
    return max([int(p["id"][:4]) for p in posts] + [0]) + 1


def produire_video(vid, x, c, apercu=None):
    print(f"\n== {x['titre']} ({x['url']})")
    res = analyse.analyser(x["url"])
    actions = [a for a in res["actions"] if a.get("note_eff", float(a.get("note", 0))) >= c["note_min_action"]][: c["actions_par_video"]]
    print(f"Gemini : {len(res['actions'])} actions, {len(actions)} retenues ({res.get('tokens')} tokens)")
    if not actions: return [], res
    tmp = tempfile.mkdtemp(prefix="dl_"); src = telecharger(x["url"], tmp)
    faits = []
    for a in actions:
        a = analyse.affiner(src, a)                       # 2e passe Gemini : impact, plan, replay, cadrage précis
        if a.get("visible") is False: print(f"  action écartée (geste pas visible) : {a.get('titre')}"); continue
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
        leg = f"{a.get('legende', '').strip()}\n\n{c.get('hashtags', '')}".strip()
        post = {"id": pid, "status": "a_valider", "titre": a["titre"], "legende": leg, "action": a, "montage": meta,
                "source": {"id": vid, "titre": x["titre"], "url": x["url"], "chaine": x["chaine"]},
                "cree_utc": C.iso(C.now()), "expires_utc": C.iso(C.now() + dt.timedelta(hours=c["expiration_h"]))}
        json.dump(post, open(f"{C.ROOT}/posts/{pid}/{pid}_fiche.json", "w"), ensure_ascii=False, indent=1)
        faits.append(post); print(f"  -> {pid} : {a['type']} {a.get('joueur')} {a.get('note')}/10 ({meta['duree']} s)")
    return faits, res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int); ap.add_argument("--video")
    ap.add_argument("--apercu", help="dossier : monte la vidéo --video sans rien publier ni enregistrer (test de réglages)")
    o = ap.parse_args(); c = C.cfg()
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
    if not todo: return print("rien à produire")
    for vid, x in todo:
        try:
            faits, res = produire_video(vid, x, c); statut = "produit" if faits else "sans_action"; err = None
        except Exception as e:
            faits, res, statut, err = [], {}, "erreur", str(e)[:300]; print("ERREUR :", err)
            if "yt-dlp" in err:
                cookies = "Sign in" in err or "cookies" in err
                bot.say("⚠️ SPORT : les cookies YouTube ont expiré. Réexporte-les (compte jetable) et mets à jour le secret YT_COOKIES." if cookies
                        else f"⚠️ SPORT : téléchargement YouTube raté pour « {x['titre']} »\n{err}")
        if faits:
            C.commit(f"production: {len(faits)} posts", ["posts"])
            def ajout(d): d.setdefault("posts", []).extend(faits)
            C.transact(C.POSTS, ajout, f"production: +{len(faits)} à valider")
        if vid in vids:
            def marque(d):
                if vid in d.get("videos", {}):
                    d["videos"][vid].update(statut=statut, erreur=err, actions=[{k: a.get(k) for k in ("type", "joueur", "note", "impact")}
                                                                                 for a in res.get("actions", [])])
            C.transact(C.CANDIDATS, marque, f"production: {vid} {statut}")
    bot.envoyer()


if __name__ == "__main__":
    main()
