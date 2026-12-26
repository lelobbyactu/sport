"""Le Lobby SPORT — outils partagés : chemins, JSON, heure, git, HTTP."""
import datetime as dt, json, os, subprocess, time, urllib.error, urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARIS = ZoneInfo("Europe/Paris")
CANDIDATS = f"{ROOT}/state/candidats.json"
POSTS = f"{ROOT}/state/posts.json"
RAW = os.environ.get("SPORT_RAW", "https://raw.githubusercontent.com/lelobbyactu/sport/main")


def load(path, default=None):
    try:
        with open(path) as f: return json.load(f)
    except (FileNotFoundError, ValueError): return default if default is not None else {}

def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: json.dump(data, f, ensure_ascii=False, indent=1)

def cfg(): return load(f"{ROOT}/config.json")
def auto(): return bool(cfg().get("auto", {}).get("actif"))      # le juge Claude valide à la place d'Alix
def now(): return dt.datetime.now(dt.timezone.utc)
def iso(t): return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def parse(s):
    if not s: return None
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

def http(method, url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"User-Agent": "lelobby-sport/1.0", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: body, code, hdr = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e: body, code, hdr = e.read(), e.code, dict(e.headers)
    except Exception as e: return 0, {"error": str(e)}, {}
    try: return code, json.loads(body or b"{}"), hdr
    except ValueError: return code, {"raw": body.decode("utf-8", "replace")}, hdr

def sh(cmd, check=True):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode: raise RuntimeError(f"{cmd} : {r.stderr[-800:]}")
    return r.stdout

def _git_setup():
    sh('git config user.name "lobby-sport-bot" && git config user.email "bot@users.noreply.github.com"')

def commit(msg, paths=("state",)):
    """Commit + push de fichiers que personne d'autre n'écrit (posts/<id>/, candidats). Sans effet hors Actions."""
    if not os.environ.get("GITHUB_ACTIONS"): return
    _git_setup(); sh(["git", "add", *paths])
    if not sh("git status --porcelain", check=False).strip(): return
    sh(["git", "commit", "-qm", msg])
    for i in range(6):
        if subprocess.run("git pull -q --rebase origin main && git push -q origin HEAD:main",
                          shell=True, cwd=ROOT).returncode == 0: return
        subprocess.run("git rebase --abort", shell=True, cwd=ROOT, capture_output=True)
        time.sleep(3 + 4 * i)
    raise RuntimeError("push impossible")

def transact(path, fn, msg):
    """Lit `path` à jour, applique fn(data) -> résultat, enregistre et pousse ; rejoue si un autre workflow a poussé entre-temps."""
    gha = bool(os.environ.get("GITHUB_ACTIONS"))
    if gha: _git_setup()
    for i in range(6):
        if gha: sh("git fetch -q origin main && git reset -q --soft origin/main && git checkout -q origin/main -- state", check=False)
        data = load(path); res = fn(data); save(path, data)
        if not gha: return res
        sh(["git", "add", path])
        if not sh("git status --porcelain -- " + path, check=False).strip(): return res
        sh(["git", "commit", "-qm", msg])
        if subprocess.run("git push -q origin HEAD:main", shell=True, cwd=ROOT).returncode == 0: return res
        time.sleep(2 + 3 * i)
    raise RuntimeError("transaction impossible : " + msg)


# ---------- mémoire de montage (mise à jour par le juge Claude, relue par la production) ----------
CONSIGNES = f"{ROOT}/memoire/consignes.md"
REGLAGES = f"{ROOT}/memoire/reglages.json"
JUGE = f"{ROOT}/state/juge.json"
RETOURS = f"{ROOT}/state/retours.json"

def reglages():
    """Réglages chiffrés du montage : {nom: valeur}. Valeurs par défaut = recette d'origine."""
    return {k: v["valeur"] for k, v in load(REGLAGES, {}).get("reglages", {}).items()}

def consignes(max_chars=6000):
    """Texte des consignes apprises, injecté tel quel dans les prompts Gemini (aucun appel en plus)."""
    try: txt = open(CONSIGNES).read()
    except FileNotFoundError: return ""
    txt = txt.split("<!-- fin des consignes -->")[0]
    return txt[:max_chars]
