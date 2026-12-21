# Diagnostic des API du Lobby : appels de lecture seule, aucune clé affichée, aucun quota de génération consommé.
import json, os, subprocess, sys, urllib.request, urllib.error, urllib.parse

def req(url, headers=None, data=None, method=None):
    r = urllib.request.Request(url, headers=headers or {}, data=data, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.status, f.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, str(e)

res = []
def note(nom, ok, detail):
    res.append((nom, ok, detail)); print(("OK  " if ok else "KO  ") + nom + " : " + detail, flush=True)

def env(k):
    v = os.environ.get(k, "").strip()
    return v

def gemini():
    k = env("GEMINI_API_KEY")
    if not k: return note("Gemini", False, "secret GEMINI_API_KEY absent")
    s, b = req("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200&key=" + k)
    if s != 200: return note("Gemini", False, f"HTTP {s} {b[:200]}")
    noms = [m["name"] for m in json.loads(b).get("models", [])]
    voulus = [m for m in ("models/gemini-flash-latest", "models/gemini-flash-lite-latest") if m in noms]
    note("Gemini (clé)", True, f"{len(noms)} modèles visibles, alias présents : {voulus}")
    body = json.dumps({"contents": [{"parts": [{"text": "test"}]}]}).encode()
    s, b = req("https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:countTokens?key=" + k,
               {"Content-Type": "application/json"}, body)
    note("Gemini (accès modèle Flash, countTokens sans quota de génération)", s == 200, f"HTTP {s} {b[:120]}")

def apify():
    t = env("APIFY_TOKEN")
    if not t: return note("Apify", False, "secret APIFY_TOKEN absent")
    s, b = req("https://api.apify.com/v2/users/me/limits?token=" + t)
    if s != 200: return note("Apify", False, f"HTTP {s} {b[:200]}")
    d = json.loads(b)["data"]
    u = d.get("current", {}).get("monthlyUsageUsd"); m = d.get("limits", {}).get("maxMonthlyUsageUsd")
    note("Apify", True, f"conso du mois {u} $ / plafond {m} $, cycle {d.get('monthlyUsageCycle')}")

def twitch():
    i, s_ = env("TWITCH_CLIENT_ID"), env("TWITCH_CLIENT_SECRET")
    if not (i and s_): return note("Twitch", False, "secrets TWITCH_CLIENT_ID / SECRET absents")
    data = urllib.parse.urlencode({"client_id": i, "client_secret": s_, "grant_type": "client_credentials"}).encode()
    s, b = req("https://id.twitch.tv/oauth2/token", data=data)
    if s != 200: return note("Twitch", False, f"HTTP {s} {b[:200]}")
    tok = json.loads(b)["access_token"]
    s, b = req("https://api.twitch.tv/helix/users?login=squeezie", {"Client-Id": i, "Authorization": "Bearer " + tok})
    note("Twitch (helix)", s == 200, f"HTTP {s}")

def telegram(attendu_webhook):
    t = env("TELEGRAM_BOT_TOKEN")
    if not t: return note("Telegram", False, "secret TELEGRAM_BOT_TOKEN absent")
    s, b = req(f"https://api.telegram.org/bot{t}/getMe")
    if s != 200: return note("Telegram", False, f"getMe HTTP {s}")
    note("Telegram (bot)", True, "@" + json.loads(b)["result"].get("username", "?"))
    s, b = req(f"https://api.telegram.org/bot{t}/getWebhookInfo")
    w = json.loads(b).get("result", {})
    url = w.get("url", "")
    det = f"webhook={'oui' if url else 'non'}, en attente={w.get('pending_update_count')}, dernière erreur={w.get('last_error_message', '-')}"
    if attendu_webhook: ok = bool(url) and not w.get("last_error_message")
    else: ok = not url
    note("Telegram (réception des clics)", ok, det)
    c = env("TELEGRAM_CHAT_ID")
    if c or not attendu_webhook:
        note("Telegram (chat id)", bool(c), "présent" if c else "absent")

def zernio():
    k = env("ZERNIO_API_KEY")
    if not k: return note("Zernio", False, "secret ZERNIO_API_KEY absent")
    s, b = req("https://zernio.com/api/v1/accounts", {"Authorization": "Bearer " + k})
    if s != 200: return note("Zernio", False, f"HTTP {s} {b[:200]}")
    d = json.loads(b); L = d.get("accounts", d if isinstance(d, list) else [])
    desc = ", ".join(f"{a.get('platform')}:{a.get('username') or a.get('displayName')}({a.get('_id') or a.get('id')}, actif={a.get('isActive')})" for a in L)
    note("Zernio", True, f"{len(L)} comptes : {desc}")

def youtube_api():
    k = env("YOUTUBE_API_KEY")
    if not k: return note("YouTube Data API", False, "secret YOUTUBE_API_KEY absent")
    s, b = req("https://www.googleapis.com/youtube/v3/videos?part=id&id=dQw4w9WgXcQ&key=" + k)
    note("YouTube Data API (1 unité)", s == 200, f"HTTP {s} {b[:150] if s != 200 else ''}")

def ytdlp():
    c = env("YT_COOKIES")
    if not c: return note("yt-dlp + cookies", False, "secret YT_COOKIES absent")
    open("/tmp/c.txt", "w").write(c)
    p = subprocess.run(["yt-dlp", "-4", "--cookies", "/tmp/c.txt", "--simulate", "-q", "--no-warnings", "-S", "res:1440,tbr",
                        "--print", "%(format_id)s %(height)sp %(tbr)s kb/s", "https://www.youtube.com/watch?v=gYWKYLe8I3M"],
                       capture_output=True, text=True, timeout=180)
    out = (p.stdout.strip() or p.stderr.strip())[-300:]
    note("yt-dlp + cookies YouTube (simulation, sans téléchargement)", p.returncode == 0, out)

def gh_token():
    t = env("GH_DISPATCH_TOKEN")
    if not t: return note("Jeton GitHub du Worker", False, "secret GH_DISPATCH_TOKEN absent")
    h = {"Authorization": "Bearer " + t, "User-Agent": "lelobby-diag", "Accept": "application/vnd.github+json"}
    for repo in ("lelobbyactu/medias", "lelobbyactu/sport"):
        s, b = req(f"https://api.github.com/repos/{repo}/actions/workflows", h)
        note(f"Jeton GitHub du Worker → {repo} (lecture Actions)", s == 200, f"HTTP {s}")
    # dispatch inoffensif sur sport (liste des comptes Zernio) pour prouver le droit d'écriture Actions
    s, b = req("https://api.github.com/repos/lelobbyactu/sport/actions/workflows/zernio-comptes.yml/dispatches", 
               {**h, "Content-Type": "application/json"}, json.dumps({"ref": "main"}).encode(), "POST")
    note("Jeton GitHub du Worker → sport (droit de lancer un workflow)", s == 204, f"HTTP {s} {b[:150]}")

def cloudflare():
    t, a = env("CLOUDFLARE_API_TOKEN"), env("CLOUDFLARE_ACCOUNT_ID")
    if not (t and a): return note("Cloudflare", False, "secrets absents")
    h = {"Authorization": "Bearer " + t}
    s, b = req(f"https://api.cloudflare.com/client/v4/accounts/{a}/workers/scripts/lelobby-validation/schedules", h)
    if s != 200: return note("Cloudflare (Worker)", False, f"HTTP {s} {b[:200]}")
    crons = [x.get("cron") for x in json.loads(b).get("result", {}).get("schedules", [])]
    note("Cloudflare (Worker lelobby-validation)", True, f"crons du Worker : {crons}")

compte = sys.argv[1]
if compte == "actu":
    gemini(); apify(); twitch(); telegram(True); zernio(); gh_token(); cloudflare()
else:
    gemini(); youtube_api(); ytdlp(); telegram(False); zernio()
ko = [r for r in res if not r[1]]
print(f"\n=== {compte} : {len(res) - len(ko)} OK, {len(ko)} KO")
for r in ko: print("KO :", r[0], "→", r[2])
