"""Marchand n°3, version émotion : montage à la main, plein écran 9:16, 30 i/s."""
import subprocess, sys, os, numpy as np
from multiprocessing import Pool
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, "/home/user/sport/scripts")
R = "/tmp/m/"; W, H, FPS, SR = 1080, 1920, 30, 48000
FONT = "/home/user/sport/scripts/fonts/Unbounded-ExtraBold.ttf"
G, N, WH = (0, 255, 136), (17, 17, 20), (255, 255, 255)
PAP, BRA, IM4, AVZ, NMQ, M20, HUF, CLUB = (R + "vid/" + x + ".mp4" for x in ("film_pap", "film_brasse", "film_4n", "avZdgv0Xcz0", "NmQk2BjelRI", "hV5_wVh_rb4", "T0HkVFUfRSo", "cfIeR5w5UjE"))
PLOTS, FIN, POD, Q400 = (R + "v2/" + x + ".mp4" for x in ("o_plots", "o_fin", "o_podium", "t_400"))
# plan : (source, début, durée à l'écran, vitesse, [(t, x, y, h)] cadre 9:16 dans l'image source)
exec(open(R + "ed/plans.py").read())
T = np.cumsum([0] + [p[2] for p in V]).tolist(); TOTAL = T[-1]
def police(txt, taille, larg=940):
    while ImageFont.truetype(FONT, taille).getlength(txt) > larg: taille -= 2
    return ImageFont.truetype(FONT, taille)
def rendre(k):
    src, d0, dur, vit, cad = V[k]; n0, n1 = round(T[k] * FPS), round(T[k + 1] * FPS); n = n1 - n0
    w, h, fr = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,r_frame_rate", "-of", "csv=p=0", src], text=True).strip().split(",")
    w, h = int(w), int(h)
    vf = f"setpts=(PTS-STARTPTS)/{vit},fps={FPS},eq=contrast=1.07:saturation=1.08:gamma=0.97"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(d0), "-t", str(dur * vit + .5), "-i", src, "-an", "-vf", vf, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    out = f"{R}ed/p{k:02d}.mp4"
    q = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-vf", "unsharp=5:5:0.5:3:3:0", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-threads", "2", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    ts, xs, ys, hs = (np.array(c, float) for c in zip(*cad)); im = None
    for i in range(n):
        b = p.stdout.read(w * h * 3)
        if len(b) == w * h * 3: im = Image.frombuffer("RGB", (w, h), b)
        t = i / FPS; z = 1 - (.05 if T[k] < CALME - .01 else 0) * max(0, 1 - t / .2)              # petit coup de zoom à chaque coupe
        ch = np.interp(t, ts, hs); cw = ch * 9 / 16; x = np.interp(t, ts, xs) + cw * (1 - z) / 2; y = np.interp(t, ts, ys) + ch * (1 - z) / 2
        cw *= z; ch *= z; x = min(max(0, x), w - cw); y = min(max(0, y), h - ch)
        f = im.resize((W, H), Image.LANCZOS, box=(x, y, x + cw, y + ch))
        q.stdin.write(habiller(f, (n0 + i) / FPS).tobytes())
    q.stdin.close(); q.wait(); p.kill(); return out
from functools import lru_cache
@lru_cache(None)
def fond():
    import top50; pa = f"{R}ed/base_{os.getpid()}.png"; top50.base_png(3, pa); a = Image.open(pa).convert("RGBA")
    o = Image.new("L", (1, H), 0)
    for y in range(1150, H): o.putpixel((0, y), int(120 * min(1, (y - 1150) / 500)))
    b = Image.new("RGBA", (W, H)); b.putalpha(o.resize((W, H))); b.alpha_composite(a); return b
@lru_cache(None)
def titre():
    import top50; return top50.bloc_titre(["PARIS 2024", "MARCHAND", "4 FOIS CHAMPION OLYMPIQUE"], 1)
@lru_cache(None)
def mot(txt, taille, coul, pilule):
    ft = police(txt, taille); b = ft.getbbox(txt); m = 26
    im = Image.new("RGBA", (b[2] + 2 * m, b[3] - b[1] + 2 * m), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if pilule: d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], 20, fill=G + (255,)); d.text((m, m - b[1]), txt, font=ft, fill=N)
    else: d.text((m, m - b[1]), txt, font=ft, fill=coul, stroke_width=8 if coul == G else 6, stroke_fill=N)
    return im
def habiller(f, t):
    f = f.convert("RGBA"); f.alpha_composite(fond())
    if t < 2.8:
        bl, hb = titre(); u = t - 2.5; sc = 1.0; a = 1.0
        if u >= 0: sc, a = (1 + .06 * u / .15, 1) if u < .15 else (1.06 * max(0, 1 - (u - .15) / .15), max(0, 1 - (u - .15) / .15))
        if a > .03:
            l = bl.resize((max(1, int(W * sc)), max(1, int(700 * sc))), Image.BILINEAR)
            if a < 1: l.putalpha(l.getchannel("A").point(lambda v: int(v * a)))
            cy = 120 + hb / 2; c = Image.new("RGBA", (W, H)); c.paste(l, (int(W / 2 - W / 2 * sc), int(1080 + cy - cy * sc)), l); f.alpha_composite(c)
    for debut, fin, y0, lignes in TEXTES:
        if not debut <= t < fin: continue
        y = y0
        for td, txt, taille, style in lignes:
            im = mot(txt, taille, G if style == "vert" else WH, style == "pilule")
            haut = im.height - 26
            if t >= td:
                u = t - td; s = 1 + (.45 if style != "blanc" else .15) * max(0, 1 - u / .16); a = min(1, (fin - t) / .12)
                m = im.resize((int(im.width * s), int(im.height * s)), Image.BILINEAR) if s > 1 else im
                if a < 1: m = m.copy(); m.putalpha(m.getchannel("A").point(lambda v: int(v * a)))
                x = int(W / 2 - m.width / 2); yy = int(y + im.height / 2 - m.height / 2)
                f.alpha_composite(m, (max(0, x), yy), (max(0, -x), 0, min(m.width, max(0, -x) + W), m.height))
            y += haut + (8 if style != "pilule" else 34)
    if t > TOTAL - .5: f = Image.blend(f, Image.new("RGBA", (W, H), (0, 0, 0, 255)), min(1, (t - TOTAL + .5) / .45))
    return f.convert("RGB")
def son(src, d0, dur):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(d0), "-t", str(dur), "-i", src, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(r, np.float32).reshape(-1, 2).copy()
def mixer():
    m = np.zeros((int((TOTAL + 1) * SR), 2), np.float32)
    def poser(x, t, g=1., fi=.04, fo=.06):
        a = np.ones(len(x), np.float32); i, o = max(1, int(fi * SR)), max(1, int(fo * SR)); a[:i] *= np.linspace(0, 1, i); a[-o:] *= np.linspace(1, 0, o)
        k = int(t * SR); x = x * a[:, None] * g; x = x[:len(m) - k]; m[k:k + len(x)] += x
    for src, d0, dur, t, cible, fi, fo in SONS:
        x = son(src, d0, dur + .06); rms = np.sqrt((x ** 2).mean()) + 1e-6; poser(x, t - (0 if t < .1 else .03), 10 ** (cible / 20) / rms, fi, fo)
    tt = np.arange(int(.9 * SR)) / SR                               # battements de cœur et impact grave (synthèse)
    def coup(f0, f1, d, g): ph = 2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-tt * 18)) / SR; s = np.sin(ph) * np.exp(-tt / d) * g; return np.stack([s, s], 1).astype(np.float32)
    for t in COEUR: poser(coup(95, 48, .09, .55), t, 1, .002, .1); poser(coup(85, 44, .08, .38), t + .2, 1, .002, .1)
    for t, g in IMPACTS: poser(coup(130, 38, .28, g), t, 1, .002, .2)
    m = m[:int(TOTAL * SR)]; e = int(.6 * SR); m[-e:] *= np.linspace(1, 0, e)[:, None]
    import wave
    m = np.tanh(m * 1.1); w = wave.open(R + "ed/son.wav", "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((m * 32000).astype(np.int16).tobytes()); w.close()
if __name__ == "__main__":
    print("durée", round(TOTAL, 2), "plans", len(V)); print([round(t, 2) for t in T])
    mixer()
    if "son" in sys.argv: sys.exit()
    faire = [int(a) for a in sys.argv[1:] if a.isdigit()] or range(len(V))
    with Pool(4) as p: p.map(rendre, faire, chunksize=1)
    outs = [f"{R}ed/p{k:02d}.mp4" for k in range(len(V))]
    open(R + "ed/l.txt", "w").write("".join(f"file '{o}'\n" for o in outs))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", R + "ed/l.txt", "-i", R + "ed/son.wav", "-af", "loudnorm=I=-14:TP=-1.2:LRA=11", "-ar", "48000",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-maxrate", "9M", "-bufsize", "18M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", R + "ed/marchand.mp4"], check=True)
