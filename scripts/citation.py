#!/usr/bin/env python3
"""Le Lobby SPORT — la phrase culte du commentateur, affichée mot par mot au moment où il la dit (demande d'Alix, 22/12/2026).

La phrase de chaque moment est écrite d'avance dans state/top50.json : « citation » (la phrase entière) et « claque » (ses derniers
mots, en grand et en vert). Une transcription gratuite (faster-whisper, sur la machine GitHub) la retrouve dans le montage.
Phrase introuvable = rien n'est affiché.

  citation.py <video> ["phrase"]     -> transcription horodatée, et position de la phrase
"""
import difflib, os, re, subprocess, sys, unicodedata
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
from PIL import Image, ImageDraw, ImageFont

W, H_BLOC, Y_BLOC = 1080, 600, 1270          # sous l'image, au-dessus des boutons Instagram
G, N, WH = (0, 255, 136), (17, 17, 20), (255, 255, 255)
SEUIL = 0.62                                 # ressemblance minimale entre la phrase et ce qui a été entendu
FONT = f"{C.ROOT}/scripts/fonts/Unbounded-ExtraBold.ttf"


def transcrire(video):
    """[(début, fin, mot)] sur la piste son."""
    from faster_whisper import WhisperModel
    m = WhisperModel(os.environ.get("WHISPER_MODELE", "small"), device="cpu", compute_type="int8")
    # le son est décodé par ffmpeg : le lecteur intégré de faster-whisper ne suit pas les dernières versions de PyAV
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    segs, _ = m.transcribe(np.frombuffer(pcm, np.float32), language="fr", word_timestamps=True, condition_on_previous_text=False)
    return [(w.start, w.end, w.word.strip()) for s in segs for w in (s.words or [])]


def _norme(s):
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if unicodedata.category(c) != "Mn"))


def trouver(mots, phrase):
    """Position de la phrase dans la transcription : (ressemblance, [(début, mot de la phrase)], fin) ou None."""
    cible = [p for p in phrase.split() if _norme(p)]; c = "".join(map(_norme, cible))
    meilleur = (0.0, 0, 0)
    for i in range(len(mots)):
        t = ""
        for j in range(i, len(mots)):
            t += _norme(mots[j][2])
            if len(t) > len(c) * 1.5: break
            r = difflib.SequenceMatcher(None, c, t, autojunk=False).ratio()
            if r > meilleur[0]: meilleur = (r, i, j)
    r, i, j = meilleur
    if r < SEUIL: return None
    lettres = []                                                  # instant de chaque lettre entendue
    for a, b, m in mots[i:j + 1]:
        n = _norme(m); lettres += [(n[k], a + (b - a) * k / len(n)) for k in range(len(n))]
    t = "".join(x for x, _ in lettres)
    blocs = difflib.SequenceMatcher(None, c, t, autojunk=False).get_matching_blocks()
    def quand(k):                                                 # lettre k de la phrase -> instant
        avant = (0, 0)
        for a, b, n in blocs:
            if a <= k < a + n: return lettres[b + k - a][1]
            if a > k: break
            avant = (a + n, b + n)
        return lettres[min(len(lettres) - 1, avant[1] + max(0, k - avant[0]))][1]
    out, k = [], 0
    for p in cible:
        out.append((quand(k), p)); k += len(_norme(p))
    return r, out, mots[j][1]


def _police(texte, taille, larg=980):
    while taille > 30 and ImageFont.truetype(FONT, taille).getlength(texte) > larg: taille -= 4
    return ImageFont.truetype(FONT, taille)


def images(mots, claque, fin, dossier, fps=30):
    """Animation transparente à partir du premier mot. mots = [(instant, mot)] ; les mots de `claque` sont en grand, en vert,
    et arrivent avec un petit zoom. Renvoie l'instant de départ dans la vidéo."""
    os.makedirs(dossier, exist_ok=True); t0 = mots[0][0]
    nc = len([p for p in (claque or "").split() if _norme(p)])
    debut, gros = mots[:len(mots) - nc], mots[len(mots) - nc:]
    lignes = []                                                   # (mots de la ligne, taille, couleur, en claquant)
    l = []
    for t, m in debut:
        if l and len(" ".join(x for _, x in l) + " " + m) > 18: lignes.append((l, 62, WH, False)); l = []
        l.append((t, m))
    if l: lignes.append((l, 62, WH, False))
    lignes += [([g], 118, G, True) for g in gros]
    # les mots en grand ont tous la taille du plus long, avec la place pour le zoom d'arrivée (x1,45) sans être coupés
    taille_gros = min((_police(g.upper(), 118, 700).size for _, g in gros), default=118)
    lignes = [(l, taille_gros if pop else s, c, pop) for l, s, c, pop in lignes]
    pose, y = [], 20
    for l, taille, coul, pop in lignes:
        texte = " ".join(m for _, m in l).upper(); ft = _police(texte, taille)
        x = (W - ft.getlength(texte)) / 2
        for t, m in l:
            pose.append((t, m.upper(), ft, x, y, coul, pop)); x += ft.getlength(m.upper() + " ")
        y += int(ft.size * 1.32)
    n = int((fin + 1.2 - t0) * fps)
    for i in range(n):
        t = t0 + i / fps; im = Image.new("RGBA", (W, H_BLOC), (0, 0, 0, 0))
        for tm, m, ft, x, y, coul, pop in pose:
            if t + 1e-3 < tm: continue
            u = t - tm; b = ft.getbbox(m); pad = 14
            mot = Image.new("RGBA", (int(b[2]) + 2 * pad, int(b[3]) + 2 * pad), (0, 0, 0, 0))
            ImageDraw.Draw(mot).text((pad, pad), m, font=ft, fill=coul, stroke_width=8 if pop else 6, stroke_fill=N)
            s = 1 + (0.45 if pop else 0.12) * max(0.0, 1 - u / 0.18)
            if s > 1: mot = mot.resize((int(mot.width * s), int(mot.height * s)), Image.BILINEAR)
            cx, cy = x - pad + (int(b[2]) + 2 * pad) / 2, y - pad + (int(b[3]) + 2 * pad) / 2
            im.alpha_composite(mot, (max(0, int(cx - mot.width / 2)), max(0, int(cy - mot.height / 2))))
        if i >= n - 8: im.putalpha(im.getchannel("A").point(lambda v, k=(n - i) / 9: int(v * k)))
        im.save(f"{dossier}/{i:04d}.png")
    return t0


def preparer(video, m, dossier):
    """Cherche la phrase du moment dans le montage. Renvoie (départ, motif des images) ou None."""
    if not m.get("citation"): return None
    try: trouve = trouver(transcrire(video), m["citation"])
    except Exception as e: print("phrase culte : transcription impossible :", str(e)[:200]); return None
    if not trouve: print(f"phrase culte introuvable : « {m['citation']} »"); return None
    r, mots, fin = trouve
    print(f"phrase culte à {mots[0][0]:.1f} s (ressemblance {r:.2f})")
    return images(mots, m.get("claque"), fin, dossier), f"{dossier}/%04d.png"


if __name__ == "__main__":
    mots = transcrire(sys.argv[1])
    for a, b, w in mots: print(f"{a:6.2f} {b:6.2f} {w}")
    if len(sys.argv) > 2: print(trouver(mots, sys.argv[2]))
