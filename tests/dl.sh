set +e
mkdir -p /tmp/out; cd /tmp/out
D="yt-dlp -4 --no-warnings -q --cookies /tmp/ck.txt -S res:1080,tbr -f bv*+ba/b --merge-output-format mp4"
$D -o /tmp/o.mp4 "https://www.youtube.com/watch?v=C-1xOZbUQos" &
$D -o /tmp/f.mp4 "https://www.youtube.com/watch?v=3nox96KbhV0" &
$D -o /tmp/t.mp4 "https://www.youtube.com/watch?v=Tdx1OR4kgpg" & wait
ffprobe -v error -show_entries format=bit_rate:stream=codec_name,r_frame_rate -of csv=p=0 /tmp/o.mp4 | sed 's/^/RES /'
c(){ ffmpeg -v error -ss $2 -t $3 -i /tmp/$1.mp4 -c:v libx264 -preset veryfast -crf 17 -maxrate 11M -bufsize 22M -c:a aac -b:a 192k $4.mp4; }
c o 0 8 o_entree; c o 60 12 o_plots; c o 212 44 o_fin; c o 344 66 o_podium; c f 262 40 f_4n400; cp /tmp/t.mp4 t_400.mp4
ls -la | sed 's/^/RES /'
git init -q && git checkout -q -b claude/sources-video2 && git config user.name sonde && git config user.email bot@users.noreply.github.com
git add -A && git commit -qm "sources Marchand (temporaire)" && git push -qf "https://x-access-token:$GT@github.com/lelobbyactu/sport.git" claude/sources-video2 && echo "RES POUSSE"
