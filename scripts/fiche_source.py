#!/usr/bin/env python3
"""Le Lobby SPORT — met de côté la vidéo source d'un moment du Top 50 et en écrit la fiche (sans Gemini).

Lancé par sources-top50.yml, un moment à la fois. La vidéo part dans un artefact GitHub « src-<id YouTube> » (90 jours) : la production
la reprend de là, donc des cookies YouTube expirés n'arrêtent plus la série. La fiche (branche claude/fiches-top50) sert à écrire
titres et phrases cultes : infos.json, transcription.txt (temps source), planche.jpg (48 images datées).

  fiche_source.py <id YouTube> <dossier>
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import citation, controle, montage as M, top50


def phrases(mots, pause=0.7, long=14):
    """Mots horodatés -> lignes « début fin texte », coupées aux silences."""
    out, l = [], []
    for m in mots:
        if l and (m[0] - l[-1][1] > pause or len(l) >= long): out.append(l); l = []
        l.append(m)
    if l: out.append(l)
    return [f"{x[0][0]:7.2f} {x[-1][1]:7.2f}  {' '.join(m[2] for m in x)}" for x in out]


def main(vid, dossier):
    os.makedirs(dossier, exist_ok=True); src = f"{dossier}/src.mp4"
    if not os.path.exists(src): src = top50.telecharger(f"https://www.youtube.com/watch?v={vid}", dossier)
    if os.path.exists(f"{dossier}/cookies.txt"): os.remove(f"{dossier}/cookies.txt")       # jamais dans l'artefact
    f = f"{dossier}/fiche"; os.makedirs(f, exist_ok=True); d = controle.duree(src); w, h, fps = M.probe(src)
    json.dump({"id": vid, "duree": round(d, 1), "largeur": w, "hauteur": h, "ips": round(float(fps), 2),
               "mbits": round(os.path.getsize(src) * 8 / d / 1e6, 2)}, open(f"{f}/infos.json", "w"), indent=1)
    vig = [(im, f"{t:.0f} s") for t in (d * (i + 0.5) / 48 for i in range(48)) if (im := controle.image(src, t, 240)) is not None]
    controle._grille(vig, 8, f"{f}/planche.jpg")
    mots = citation.transcrire(src)
    json.dump([[round(a, 2), round(b, 2), m] for a, b, m in mots], open(f"{f}/mots.json", "w"), ensure_ascii=False)
    open(f"{f}/transcription.txt", "w").write("\n".join(phrases(mots)) + "\n")
    print(open(f"{f}/infos.json").read())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
