set +e
mkdir -p /tmp/out; cd /tmp/out
D="yt-dlp -4 --no-warnings -q --cookies /tmp/ck.txt -S res:1080,tbr -f bv*+ba/b --merge-output-format mp4"
$D -o /tmp/o.mp4 "https://www.youtube.com/watch?v=C-1xOZbUQos" &
$D -o /tmp/f.mp4 "https://www.youtube.com/watch?v=3nox96KbhV0" &
$D -o /tmp/t.mp4 "https://www.youtube.com/watch?v=Tdx1OR4kgpg" & wait
ffprobe -v error -show_entries format=bit_rate:stream=codec_name,r_frame_rate -of csv=p=0 /tmp/o.mp4 | sed 's/^/RES /'
c(){ ffmpeg -v error -ss $2 -t $3 -i /tmp/$1.mp4 -c:v libx264 -preset veryfast -crf 14 -c:a aac -b:a 192k $4.mp4; }
c o 0 8 o_entree; c o 60 12 o_plots; c o 192 64 o_fin; c o 344 66 o_podium; c f 262 40 f_4n400; cp /tmp/t.mp4 t_400.mp4
python3 - <<'P'
import subprocess, numpy as np
from faster_whisper import WhisperModel
m = WhisperModel('small', device='cpu', compute_type='int8')
for s, a, d in [("f", 262, 40), ("f", 380, 60), ("f", 540, 40), ("f", 705, 45), ("t", 90, 60)]:
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(a), "-t", str(d), "-i", f"/tmp/{s}.mp4", "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(r, np.int16).astype(np.float32) / 32768
    for g in m.transcribe(x, language="fr", word_timestamps=True)[0]:
        print("RES", s, a, " ".join(f"{w.word.strip()}@{w.start:.1f}" for w in g.words), flush=True)
P
ls -la | sed 's/^/RES /'
git init -q && git checkout -q -b claude/sources-video2 && git config user.name sonde && git config user.email bot@users.noreply.github.com
git add -A && git commit -qm "sources Marchand (temporaire)" && git push -qf "https://x-access-token:$GT@github.com/lelobbyactu/sport.git" claude/sources-video2 && echo "RES POUSSE"
