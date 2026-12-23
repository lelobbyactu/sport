set +e
mkdir -p /tmp/out; cd /tmp/out
for u in mranto02/video/7397158526386244897 mae061942/video/7397877531703069984 olympics/video/7667485634105298208 gritcore.official/video/7375721905896181025 ina.fr/video/7397902440034503968 olympics/video/7393269225797864737 justineinthecorner/video/7400292542018899232; do
 yt-dlp -4 --no-warnings -q -o "%(uploader)s_%(id)s.%(ext)s" "https://www.tiktok.com/@$u" || echo "RES ERR $u"; done
ls -la | sed 's/^/RES /'
git init -q && git checkout -q -b claude/sources-inspi && git config user.name sonde && git config user.email bot@users.noreply.github.com
git add -A && git commit -qm "inspis (temporaire)" && git push -qf "https://x-access-token:$GT@github.com/lelobbyactu/sport.git" claude/sources-inspi && echo "RES POUSSE"
