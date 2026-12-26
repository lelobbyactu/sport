#!/usr/bin/env python3
"""Le Lobby SPORT — validation Telegram et publication Zernio, SANS IA (GitHub Actions toutes les 10 min).

  bot.py envoyer     -> envoie à Alix les posts « a_valider » pas encore envoyés (vidéo + légende + boutons)
  bot.py lire        -> lit les clics (getUpdates) : ✅ Poster | ❌ Non | 🎨 Effet raté ; /start donne l'id du chat
  bot.py publier [--essai]  -> à un créneau (config creneaux_paris), publie le post validé le mieux noté via Zernio
  bot.py tout        -> lire + publier + envoyer + ménage, puis écoute les clics pendant ECOUTE_S secondes

Secrets : TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, ZERNIO_API_KEY. Pas de Worker : on interroge Telegram (getUpdates).
Le bot reste à l'écoute entre deux lancements : un clic est traité en quelques secondes.
"""
import datetime as dt, json, os, shutil, subprocess, sys, tempfile, time, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

TG = "https://api.telegram.org"
ZR = "https://zernio.com/api/v1"
OFFSET = f"{C.ROOT}/state/telegram.json"


def tg(method, fields, files=None):
    url = f"{TG}/bot{os.environ['TELEGRAM_BOT_TOKEN'].strip()}/{method}"
    if files:
        b = uuid.uuid4().hex; parts = []
        for k, v in fields.items():
            v = json.dumps(v) if isinstance(v, (dict, list)) else v
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        for k, (name, content, mime) in files.items():
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\nContent-Type: {mime}\r\n\r\n'.encode() + content + b"\r\n")
        parts.append(f"--{b}--\r\n".encode())
        code, j, _ = C.http("POST", url, b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={b}"}, timeout=300)
    else:
        code, j, _ = C.http("POST", url, json.dumps(fields).encode(), {"Content-Type": "application/json"})
    if code != 200 or not j.get("ok"): raise RuntimeError(f"Telegram {method} : {code} {j.get('description') or j.get('error', '')}")
    return j["result"]


def repondre(q, texte):
    """Bulle de confirmation sur le bouton. Telegram la refuse passé quelques secondes et le bot ne passe que toutes les 10 min :
    ce refus ne doit jamais faire échouer le run (le clic serait relu sans fin et plus rien ne serait publié)."""
    try: tg("answerCallbackQuery", {"callback_query_id": q["id"], "text": texte})
    except RuntimeError as e: print("bulle non affichée :", e)


def chat(): return os.environ.get("TELEGRAM_CHAT_ID", "").strip()

def say(text):
    if chat():
        try: tg("sendMessage", {"chat_id": chat(), "text": text[:4000], "disable_web_page_preview": True})
        except Exception as e: print("message non envoyé :", e)


def alerter(cle, text):
    """Alerte Telegram envoyée une seule fois par clé (le bot repasse toutes les 10 min)."""
    if cle in C.load(OFFSET, {}).get("alertes", []): return
    say(text)
    def f(d): d["alertes"] = (d.get("alertes", []) + [cle])[-50:]
    C.transact(OFFSET, f, f"bot: alerte {cle}")


def num(x): return x["id"][:4]
def update(pid, fields, msg):
    def f(data):
        x = next(i for i in data["posts"] if i["id"] == pid); x.update(fields); return dict(x)
    return C.transact(C.POSTS, f, msg)


# ---------- envoyer ----------
def clavier(n):
    return {"inline_keyboard": [[{"text": "✅ Poster", "callback_data": f"ok:{n}"}, {"text": "❌ Non", "callback_data": f"non:{n}"}],
                                [{"text": "🎵 Je poste avec ma musique", "callback_data": f"moi:{n}"}],
                                [{"text": "🎨 Effet raté", "callback_data": f"effet:{n}"}, {"text": "🏷️ Titre nul", "callback_data": f"titre:{n}"}]]}

def video_telegram(path, duree):
    """Telegram refuse plus de 50 Mo : au-delà, on envoie une copie réencodée (la publication garde l'original)."""
    if os.path.getsize(path) > 49_000_000:
        debit = int(44_000_000 * 8 / (duree or 75)) - 160_000
        if not shutil.which("ffmpeg"): C.sh("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg")
        with tempfile.TemporaryDirectory() as d:
            C.sh(f'ffmpeg -v error -y -i "{path}" -c:v libx264 -preset medium -b:v {debit} -maxrate {debit} -bufsize {2 * debit} '
                 f'-c:a copy -movflags +faststart "{d}/v.mp4"')
            with open(f"{d}/v.mp4", "rb") as f: return f.read()
    with open(path, "rb") as f: return f.read()


def envoyer():
    if not chat(): return print("TELEGRAM_CHAT_ID manquant : envoie /start au bot")
    posts = C.load(C.POSTS, {"posts": []})["posts"]
    for x in [p for p in posts if p["status"] == "a_valider" and not p.get("telegram_msg")]:
        path = f"{C.ROOT}/posts/{x['id']}/{x['id']}.mp4"
        if not os.path.exists(path): print("vidéo absente :", path); continue
        exp = C.parse(x["expires_utc"]).astimezone(C.PARIS).strftime("%d/%m %H:%M")
        j = x.get("juge") or {}
        juge = f"⚖️ Juge : {j['raison'][:200]}\n" if j.get("raison") else ""
        drops = (x.get("montage") or {}).get("drops") or []
        son = f"🎵 Drop du son : {', '.join(f'{d:.1f} s'.replace('.', ',') for d in drops[:6])}\n" if drops else ""
        if x.get("format") == "compil":
            tete = f"🎬 #{num(x)} · compil {len(x.get('actions', []))} actions · {x['action'].get('joueur', '')}\n"
        else:
            tete = f"🏀 #{num(x)} · {x['action']['type']} · {x['action'].get('joueur', '')} · Gemini {x['action'].get('note')}/10\n"
        cap = (f"{'🔁 V2 · ' if x.get('v2') else ''}{tete}{son}{juge}"
               f"Source : {x['source']['titre']}\nÀ valider avant le {exp} (Paris)\n\n{x['legende']}")[:1024]
        video = video_telegram(path, (x.get("montage") or {}).get("duree"))
        # sans dimensions, Telegram n'analyse pas les vidéos de plus de 10 Mo et les affiche écrasées entre des bandes noires
        dims = {"width": 1080, "height": 1920, "duration": int(round((x.get("montage") or {}).get("duree") or 0))}
        r = tg("sendVideo", {"chat_id": chat(), "caption": cap, **dims, "supports_streaming": "true", "reply_markup": clavier(num(x))},
               {"video": (f"{x['id']}.mp4", video, "video/mp4")})
        update(x["id"], {"telegram_msg": r["message_id"], "envoi_utc": C.iso(C.now())}, f"bot: envoi {x['id']}")


# ---------- lire les clics ----------
def rafraichir():
    """Dans GitHub Actions, repart de main : pendant l'écoute, la production a pu ajouter des posts."""
    if os.environ.get("GITHUB_ACTIONS"): C.sh("git fetch -q origin main && git reset -q --hard origin/main")


def lire(attente=0):
    st = C.load(OFFSET, {"offset": 0})
    ups = tg("getUpdates", {"offset": st["offset"], "timeout": attente, "allowed_updates": ["message", "callback_query"]})
    if not ups: return False
    rafraichir()
    for u in ups:
        print("reçu :", u["update_id"], (u.get("callback_query") or {}).get("data") or "message", flush=True)
        m = u.get("message") or {}
        if m and str(m.get("chat", {}).get("id")) == chat() and m.get("text") and not m["text"].startswith("/"):
            commentaire(m); continue
        if "message" in u and u["message"].get("text", "").startswith("/start"):
            cid = u["message"]["chat"]["id"]
            if not chat():
                tg("sendMessage", {"chat_id": cid, "text": f"Salut ! Ton identifiant de chat : {cid}\nColle-le à Claude pour finir de me brancher."})
            continue
        q = u.get("callback_query")
        if not q or str(q["message"]["chat"]["id"]) != chat(): continue
        action, n = (q.get("data") or ":").split(":", 1)
        posts = C.load(C.POSTS, {"posts": []})["posts"]
        x = next((p for p in posts if p["id"].startswith(n + "-")), None)
        if not x: repondre(q, "Post introuvable"); continue
        if action == "poste":                       # Alix a posté à la main depuis Instagram : la série avance
            if x["status"] != "manuel": repondre(q, f"Déjà {x['status']}"); continue
            jour = C.now().astimezone(C.PARIS).date().isoformat()
            update(x["id"], {"status": "publie", "creneau": f"{jour} manuel", "publie_utc": C.iso(C.now())}, f"bot: #{n} posté à la main")
            serie_publiee(x); repondre(q, "Noté, merci !"); boutons(q, [[{"text": "✅ Posté", "callback_data": "x:0"}]])
            continue
        statut, texte = {"ok": ("valide", "✅ Validé : part au prochain créneau"),
                         "moi": ("manuel", "🎵 À toi de poster : rien ne partira tout seul"),
                         "non": ("refuse", "❌ Écarté"),
                         "effet": ("refuse", "🎨 Noté : effet raté, je corrige la recette"),
                         "titre": ("refuse", "🏷️ Noté : titre à revoir")}.get(action, (None, None))
        if not statut: continue
        if x["status"] not in ("a_valider", "valide", "manuel"):
            repondre(q, f"Déjà {x['status']}"); continue
        update(x["id"], {"status": statut, "decision": action, "decision_utc": C.iso(C.now())}, f"bot: #{n} {action}")
        retour(x, "ok" if action == "moi" else action)
        repondre(q, texte)
        if action == "moi":
            try: a_poster(x, n)
            except Exception as e: print("message « à poster » non envoyé :", e); say(f"⚠️ #{n} : {C.RAW}/posts/{x['id']}/{x['id']}.mp4")
        if action == "ok": say(f"✅ #{n} validé : il part au prochain créneau ({' ou '.join(C.cfg()['creneaux_paris'])}, heure de Paris).")
        if action in ("non", "effet", "titre"):      # une phrase d'Alix vaut mieux qu'un bouton : le juge en fera une consigne
            try:
                r = tg("sendMessage", {"chat_id": chat(), "text": f"#{n} : en une phrase, qu'est-ce qui ne va pas ? (facultatif, "
                                       "réponds à ce message ; le juge s'en sert pour corriger les prochains montages)",
                                       "reply_markup": {"force_reply": True, "input_field_placeholder": "ex. on ne voit pas le dunk"}})
                def f(d): d.setdefault("attente", {})[str(r["message_id"])] = x["id"]
                C.transact(C.RETOURS, f, f"bot: question #{n}")
            except Exception as e: print("question non envoyée :", e)
        boutons(q, [[{"text": texte, "callback_data": "x:0"}]])
    def f(d): d["offset"] = ups[-1]["update_id"] + 1
    C.transact(OFFSET, f, "bot: offset telegram")
    return True


def boutons(q, lignes):
    try: tg("editMessageReplyMarkup", {"chat_id": chat(), "message_id": q["message"]["message_id"], "reply_markup": {"inline_keyboard": lignes}})
    except Exception: pass


def a_poster(x, n):
    """Instagram ne permet pas de créer un brouillon par l'API : on donne à Alix la vidéo HD et la légende à copier."""
    tg("sendMessage", {"chat_id": chat(), "text": f"#{n} : 1. enregistre la vidéo HD {C.RAW}/posts/{x['id']}/{x['id']}.mp4 (ou celle du message "
                       "au-dessus)\n2. dans Instagram, crée le reel, ajoute ta musique, colle la légende ci-dessous\n3. une fois en ligne, "
                       "touche « C'est posté »",
                       "reply_markup": {"inline_keyboard": [[{"text": "✅ C'est posté", "callback_data": f"poste:{n}"},
                                                             {"text": "❌ Finalement non", "callback_data": f"non:{n}"}]]}})
    say(x["legende"])


def serie_publiee(x):
    """La série Top 50 n'avance qu'à la publication : ce qui est sur le compte fait foi."""
    if not x.get("top50"): return
    def f(d):
        for m in d["moments"]:
            if m["rang"] == x["top50"]["rang"]: m["statut"] = "publie"; m["post"] = x["id"]
    C.transact(f"{C.ROOT}/state/top50.json", f, f"bot: Top 50 #{x['top50']['rang']} publié")


def ecouter(duree):
    """Attente longue sur Telegram : chaque clic est traité dès qu'il arrive."""
    fin = time.time() + duree
    while fin - time.time() > 5:
        try:
            if lire(int(min(50, fin - time.time()))): publier()
        except Exception as e:                      # « Conflict » = un autre programme lit les clics de ce bot
            print("écoute :", e, flush=True); time.sleep(10)


def retour(x, action):
    """Chaque clic d'Alix est gardé pour le juge Claude (state/retours.json) : il le transforme en consigne de montage."""
    def f(d):
        d.setdefault("retours", []).append({"id": f"{x['id']}:{action}:{C.now():%Y%m%d%H%M%S}", "post": x["id"],
                                            "type": x["action"]["type"], "retour": action, "v2": bool(x.get("v2")),
                                            "verdict_juge": (x.get("juge") or {}).get("verdict"), "date": C.iso(C.now())})
        d["retours"] = d["retours"][-300:]
    C.transact(C.RETOURS, f, f"bot: retour {action} #{num(x)}")


def commentaire(m):
    """Texte d'Alix : réponse à la question « qu'est-ce qui ne va pas ? », ou message libre qui commence par #0005."""
    rep_id = str((m.get("reply_to_message") or {}).get("message_id", ""))
    txt = m["text"].strip()
    def f(d):
        pid = d.get("attente", {}).pop(rep_id, None)
        if not pid and txt.startswith("#"):
            n = txt[1:5]; pid = next((r["post"] for r in reversed(d.get("retours", [])) if r["post"].startswith(n)), None)
        if not pid: return None
        r = next((r for r in reversed(d.get("retours", [])) if r["post"] == pid), None)
        if r is None:
            r = {"id": f"{pid}:texte:{C.now():%Y%m%d%H%M%S}", "post": pid, "retour": "texte", "date": C.iso(C.now())}
            d.setdefault("retours", []).append(r)
        r["commentaire"] = (r.get("commentaire", "") + " " + txt).strip()[:1000]; r.pop("traite", None)
        return pid
    pid = C.transact(C.RETOURS, f, "bot: commentaire d'Alix")
    if pid: say(f"📝 Noté pour #{pid[:4]} : le juge en tiendra compte au prochain passage.")


def alerte_juge():
    """Si des posts attendent le juge depuis trop longtemps (tâche Claude en pause ?), prévenir Alix une fois."""
    c = C.cfg().get("juge", {}); h = c.get("alerte_h", 6); t = C.now()
    vieux = [p for p in C.load(C.POSTS, {"posts": []})["posts"] if p["status"] == "a_juger" and not p.get("alerte")
             and (t - C.parse(p["cree_utc"])).total_seconds() > h * 3600]
    if not vieux: return
    say(f"⚖️ SPORT : {len(vieux)} montage(s) attendent le juge Claude depuis plus de {h} h. La tâche planifiée du juge est "
        "peut-être en pause (claude.ai, Tâches planifiées).")
    ids = {p["id"] for p in vieux}
    def f(d):
        for p in d["posts"]:
            if p["id"] in ids: p["alerte"] = C.iso(t)
    C.transact(C.POSTS, f, "bot: alerte juge")


# ---------- publier ----------
def zr(method, path, body=None, headers=None):
    h = {"Authorization": f"Bearer {os.environ['ZERNIO_API_KEY']}", "Content-Type": "application/json", **(headers or {})}
    code, j, _ = C.http(method, f"{ZR}{path}", json.dumps(body).encode() if body is not None else None, h)
    return code, j

def creneau_actuel(c, t):
    p = t.astimezone(C.PARIS)
    for s in c["creneaux_paris"]:
        hh, mm = map(int, s.split(":")); debut = p.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if debut <= p < debut + dt.timedelta(minutes=c["creneau_fenetre_min"]): return f"{p.date()} {s}"
    return None

def publier(essai=False):
    c, t = C.cfg(), C.now(); slot = creneau_actuel(c, t)
    posts = C.load(C.POSTS, {"posts": []})["posts"]
    for x in posts:   # expirations
        if x["status"] in ("a_valider", "valide", "a_juger", "v2_demandee") and C.parse(x["expires_utc"]) < t:
            update(x["id"], {"status": "expire"}, f"bot: {x['id']} expiré")
    if not slot and not essai: return print("hors créneau")
    if any(p.get("creneau") == slot for p in posts): return print("créneau déjà servi")
    jour = t.astimezone(C.PARIS).date().isoformat()
    if sum(1 for p in posts if (p.get("creneau") or "").startswith(jour)) >= c["max_posts_jour"]: return print("plafond du jour")
    prets = sorted((p for p in posts if p["status"] == "valide" and C.parse(p["expires_utc"]) > t),
                   key=lambda p: (-float(p["action"].get("note", 0)), (p.get("top50") or {}).get("rang", 99)))
    if not prets:
        if slot and C.auto():                              # demande d'Alix (26/12) : prévenu si un post ne part pas
            bloque = [p for p in posts if p["status"] in ("a_juger", "v2_demandee")]
            alerter(f"vide {slot}", "⚠️ SPORT : rien ne part ce soir. " + (
                f"La vidéo #{num(bloque[0])} est montée mais n'a pas été jugée à temps." if bloque else
                "Aucune vidéo prête : soit le montage n'était pas assez bon, soit la production a raté. Claude vérifie au prochain contrôle."))
        return print("aucun post validé")
    x = prets[0]; acc = c["zernio_accounts"]
    plats = [k for k in ("instagram", "tiktok") if acc.get(k)]
    url = f"{C.RAW}/posts/{x['id']}/{x['id']}.mp4"
    body = {"content": x["legende"], "publishNow": True, "mediaItems": [{"type": "video", "url": url}],
            "platforms": [{"platform": p, "accountId": acc[p], **({"platformSpecificData": {"contentType": "reels",
                          "instagramThumbnail": url.replace(".mp4", "_cover.jpg")}} if p == "instagram" else {})} for p in plats]}
    if "tiktok" in plats:
        body["tiktokSettings"] = {"privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True, "allow_duet": True,
                                  "allow_stitch": True, "content_preview_confirmed": True, "express_consent_given": True}
    if essai: return print(json.dumps(body, ensure_ascii=False, indent=1))
    if not plats: return say("⚠️ Comptes Zernio de Le Lobby SPORT pas encore configurés : rien publié.")
    code, j = zr("POST", "/posts", body, {"Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL, f"sport/{x['id']}"))})
    if code not in (200, 201):
        print(f"Zernio a refusé ({code}) {str(j)[:300]}")
        return alerter(f"zernio {slot}", f"⚠️ SPORT : le post #{num(x)} n'est pas parti, Zernio a refusé ({code}) {str(j)[:300]}. Je réessaie toutes les 10 min pendant le créneau.")
    update(x["id"], {"status": "publie", "creneau": slot, "publie_utc": C.iso(t),
                     "zernio_id": (j.get("post") or j).get("_id") or (j.get("post") or j).get("id")}, f"bot: publié {x['id']}")
    serie_publiee(x)
    say(f"🚀 #{num(x)} en ligne : {x['titre']}")


def menage():
    """Supprime les mp4 de plus de 3 jours (les couvertures et fiches restent)."""
    t = C.now(); posts = C.load(C.POSTS, {"posts": []})["posts"]; rm = []
    for x in posts:
        f = f"{C.ROOT}/posts/{x['id']}/{x['id']}.mp4"
        if os.path.exists(f) and (t - C.parse(x["cree_utc"])).days >= 3 and x["status"] not in ("a_valider", "manuel", "valide", "a_juger"):
            os.remove(f); rm.append(f)
    if rm: C.commit(f"ménage: {len(rm)} vidéos", ["posts"])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tout"
    if cmd in ("lire", "tout"): lire()
    if cmd in ("publier", "tout"): publier("--essai" in sys.argv)
    if cmd in ("envoyer", "tout"): envoyer()
    if cmd == "tout": alerte_juge(); menage(); ecouter(float(os.environ.get("ECOUTE_S", "0")))
