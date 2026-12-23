set +e
git clone -q --depth 1 https://github.com/lelobbyactu/sport /tmp/vide 2>/dev/null
mkdir -p /tmp/out; cd /tmp/out
D="yt-dlp -4 --no-warnings -q --cookies /tmp/ck.txt -S res:1080,tbr -f bv*+ba/b --merge-output-format mp4"
for i in C-1xOZbUQos cfIeR5w5UjE T0HkVFUfRSo hV5_wVh_rb4 aINaijIIpQc JfnLqftuosc n72njThWJO8 NmQk2BjelRI kLabFUiD23k hTABt7e-2rg avZdgv0Xcz0; do $D -o "$i.mp4" "https://www.youtube.com/watch?v=$i" || echo "RES ERR $i"; done
$D -o /tmp/film.mp4 "https://www.youtube.com/watch?v=3nox96KbhV0"
for s in "0 270 film_a" "380 60 film_pap" "500 80 film_brasse" "690 70 film_4n"; do set -- $s; ffmpeg -v error -ss $1 -t $2 -i /tmp/film.mp4 -c copy "$3.mp4"; done
for f in *.mp4; do s=$(stat -c %s "$f"); [ $s -gt 95000000 ] && { d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f"); b=$(python3 -c "print(int(88e6*8/$d-160000))"); ffmpeg -v error -y -i "$f" -c:v libx264 -preset veryfast -b:v $b -maxrate $b -bufsize $((b*2)) -c:a aac -b:a 160k /tmp/r.mp4 && mv /tmp/r.mp4 "$f"; }; done
ls -la | sed 's/^/RES /'
git init -q && git checkout -q -b claude/sources-video && git config user.name sonde && git config user.email bot@users.noreply.github.com
git add -A && git commit -qm "sources Marchand (temporaire)" && git push -qf "https://x-access-token:$GT@github.com/lelobbyactu/sport.git" claude/sources-video && echo "RES POUSSE"
