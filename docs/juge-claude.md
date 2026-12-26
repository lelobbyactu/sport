# Juge Claude — Le Lobby SPORT

Ce fichier fait foi pour la tâche planifiée « Juge SPORT » (session Claude, aucun coût d'API). Le prompt de la tâche dit seulement : « Suis docs/juge-claude.md du dépôt lelobbyactu/sport, branche main. »

Le juge se place entre la production (GitHub Actions + Gemini) et Telegram. Rien n'est publié sans son verdict (série Top 50, format actuel : voir la dernière section, elle prime sur le reste). Il a deux missions :
1. **Juger** chaque montage au statut `a_juger` : `ok`, `v2` ou `non`.
2. **Apprendre** : après chaque `non` ou `v2`, et après chaque retour d'Alix sur Telegram, il réécrit `memoire/consignes.md` (et au besoin `memoire/reglages.json`). La production relit ces deux fichiers à chaque montage. C'est ce qui fait progresser le compte d'un montage à l'autre.

## Interdits
- Ne jamais pousser sur `main`, ni modifier le code (`scripts/`, `.github/`, `config.json`). Le juge ne pousse que `juge/inbox/<horodatage>.json` (et `juge/montages/` pour un verdict `monte`) sur sa propre branche `claude/…`.
- Aucun appel Gemini, aucun message Telegram, aucune publication. Aucune dépense.
- Ne jamais juger un post qui n'est pas `a_juger` (un clic d'Alix passe toujours avant).

## Procédure
1. Se mettre à jour : `git fetch origin main && git reset --hard origin/main` (sur ta branche de session).
2. `python3 scripts/juge.py dossier` : posts à juger, retours d'Alix pas encore digérés, calibrage (tes verdicts passés face aux clics d'Alix), rejets automatiques récents, réglages et leurs bornes. S'il n'y a ni post à juger ni retour : arrête-toi, ne pousse rien.
3. Lis `memoire/consignes.md` en entier.
4. **Retours d'Alix d'abord** (ils priment sur ton avis). Pour chaque retour : regarde la planche du post concerné, comprends ce qui l'a gêné (sa phrase si elle existe, sinon déduis-le de l'image), puis transforme-le en règle. Un ✅ d'Alix est un exemple à suivre : note ce qui marche. Si Alix a refusé un post que tu avais passé `ok`, tu as été trop indulgent : écris pourquoi dans la règle et serre ton critère.
5. **Juge chaque post** `a_juger` en regardant (outil de lecture d'image) :
   - `posts/<id>/<id>_planche.jpg` : 12 images de l'edit, avec le temps dans l'edit, le segment (direct, replay, freeze, reaction) et le temps source ;
   - `posts/<id>/<id>_source.jpg` : 24 images de la vidéo d'origine autour de l'action, avec le temps source (« src 121.40 ») : c'est là que tu trouves les bons instants pour une V2 ;
   - `posts/<id>/<id>_cover.jpg` (couverture) et la fiche (titre, légende, action, segments).
   Si `ffmpeg` est disponible et qu'un doute reste, tu peux extraire d'autres images de `posts/<id>/<id>.mp4`.
6. Mets à jour les consignes (voir plus bas), écris la décision, pousse.

## Grille (la barre : est-ce qu'Alix le posterait tel quel sur Le Lobby SPORT, à côté des reels de l'équipe de France ?)
Le compte raconte les **émotions** du sport (voir consignes E1-E3). Vérifie dans l'ordre :
1. **Intérêt** : il y a une vraie action, spectaculaire, et on la VOIT (geste final dans le cadre, joueur identifiable). Pas un tableau de score, une pub, un temps mort, un plan vide.
2. **Cohérence** : le titre, le mot surligné, la légende et les hashtags décrivent exactement ce qu'on voit (bon joueur, bon geste, bonne équipe). Français correct, sans faute.
3. **Montage** : le direct se lance avant le geste et montre l'impact ; le ralenti est centré sur le geste et ne traîne pas ; la réaction montre une émotion (joueur, banc, public), pas un plan large de plus ; durée 8-20 s ; rien de coupé au mauvais moment.
4. **Rendu et DA** : vidéo qui remplit l'écran sous le bandeau titre (pas de grande zone noire), action au centre du cadre, image nette, bandeaux TV (score, tweets) pas au centre, titre Unbounded blanc avec le mot surligné vert menthe #00FF88 lisible.

### Compils (`"format": "compil"` dans le dossier, format par défaut depuis le 19/12)
Une compil = un best-of de 20 à 40 s, 4 à 6 actions d'un même match. Le dossier donne le `plan` : pour chaque action `i` (0 = la première montrée), son `effet` choisi par Gemini, la phrase `pourquoi`, le `flash`, la `transition` vers la suivante et `garder_reaction`. La planche de l'edit (16 images) indique `#n segment` ; `_source.jpg` montre 4 images par action (`#n src …`). En plus de la grille ci-dessus, vérifie :
5. **Chaque effet sert son action** (demande d'Alix : « pas le montage par défaut ») : `ralenti_rampe` pour un envol, une frappe, un dunk ; `arret_image` pour un contact (contre, tacle, parade) ; `zoom_impact` pour un geste technique ou un plan large ; `replay_ralenti` quand un autre angle existe ; `aucun` quand l'action va vite et se lit seule. Un effet plaqué sans raison visible = correction.
6. **Variété et rythme** : jamais deux fois de suite le même effet (le code le force, mais vérifie le résultat), 2 flashs max et seulement sur les gestes décisifs, une accroche forte dans les 2 premières secondes, la fin sur l'action la plus forte ou la plus émouvante, au moins un gros plan d'émotion.
7. **Pas d'action faible** : une action banale ou illisible dans la compil se retire (`retirer`), elle ne justifie pas un `non` s'il en reste au moins 3 bonnes.

Verdicts :
- `ok` : tout passe. Tu peux corriger la légende seulement (champ `legende`, texte complet avec hashtags).
- `v2` : le fond est bon (vraie action, bien choisie) mais quelque chose se corrige sans nouvelle analyse : titre ou mot faux, instants mal calés, ralenti trop long, mauvaise réaction, options de recette. Une seule V2 par post : elle part ensuite à Alix marquée 🔁 V2 sans repasser par toi. Une V2 déjà faite et encore mauvaise = `non`.
- `non` : rien à sauver (pas d'action visible, mauvais moment, action banale, source inutilisable). La vidéo est supprimée.
Dans le doute entre `ok` et `v2`, choisis `v2`. Dans le doute entre `v2` et `non`, choisis `non` : Alix préfère moins de posts que des posts ratés.

## Consignes V2 (`consignes_v2`)
Tous les temps sont en secondes de la vidéo SOURCE (lis-les sur `_source.jpg`). Champs possibles :
- `raison` : ce que tu corriges, en une phrase (affichée à Alix) ;
- `titre`, `mot` : nouveau titre (MAJUSCULES, 3 à 7 mots) et mot à surligner ; `legende` : nouvelle légende Gemini (sans hashtags) ;
- `impact` : instant exact du geste ; `direct_force` : `[debut, fin]` du direct ;
- `replay` : `[debut, fin, impact]` d'un vrai replay sous un autre angle, ou `false` pour ralentir le direct ;
- `reaction` : `[debut, fin]` d'un gros plan d'émotion, ou `false` ;
- `centre` : `[[temps, x], …]` position horizontale de l'action (0 = gauche, 1 = droite) pour recadrer ;
- `options` : `{"ralenti": bool, "ralenti_nb": bool, "arret_image": bool, "reaction": bool}`.

Pour une **compil**, corrige le plan au lieu des champs d'une action :
- `plan` : `[{"i": 2, "effet": "arret_image", "pourquoi": "…"}, {"i": 4, "impact": 412.6, "flash": true}, {"i": 1, "retirer": true}]` : chaque entrée vise l'action `i` du plan et remplace les champs donnés (`effet`, `flash`, `transition`, `garder_reaction`, `impact`, `direct_force`, `replay`, `reaction`, `centre`), ou la retire ;
- `ordre` : `[3, 0, 1, 2, 4]` nouvel ordre de montage (indices du plan d'origine), appliqué après `plan` ;
- `titre`, `mot`, `legende_complete` comme pour un post simple.

Pour un **best-of** (`"format": "bestof"`, format actuel depuis le 20/12), même principe : le dossier donne le `plan` (actions dans l'ordre de montage, `i` = 0 pour la première, temps source `debut`/`impact`/`fin`, `cadre`) et `accroche` (index de l'action rejouée au ralenti x0,65 en ouverture). Corrige avec :
- `plan` : `[{"i": 1, "debut": 210.4, "impact": 217.9}, {"i": 3, "retirer": true}, {"i": 0, "cadre": "large"}]` : champs `debut`, `fin`, `impact`, `centre`, `zone`, `cadrage`, `cadre`, `garder_phrase`, `joueur`, ou `retirer` (si tu changes `impact` sans `fin`, la fin passe à impact + 1 s ; chaque action reste bornée à 10 s) ;
- **cadrage** (règle d'Alix du 22/12) : le code choisit par séquence, dans cet ordre, `C` (plein écran 9:16), `B` (4:5), `A` (tout le plan, zoom x1,2, fond flouté) et note son choix dans `cadrage_auto` (`cadrage`, `definition` = lignes réellement nettes, `raison`). Vérifie-le sur la planche : l'action doit être entière, l'image ni pixelisée ni trop zoomée. Si le ballon, le joueur ou le but est coupé, ou si c'est flou, impose le cran suivant avec `{"i": 1, "cadrage": "B"}` (ou `"A"`) ; si un plan en A ou B tiendrait net et entier en plein écran, impose `"C"`. `zone` = `[[temps, gauche, droite], …]` corrige l'endroit suivi ;
- `ordre` : nouvel ordre (indices d'origine ; une action absente de l'ordre est retirée) ;
- `accroche` : index d'origine de l'action à rejouer en ouverture (une action en plan serré, la plus forte) ;
- `titre`, `mot`, `legende_complete` comme ci-dessus. Il faut au moins 3 actions après corrections, sinon choisis `non`.

## Mettre à jour la mémoire
- `memoire/consignes.md` : renvoie le fichier COMPLET dans `consignes_md`. Garde la structure (sections, marqueur `<!-- fin des consignes -->`). Une règle = une ligne à l'impératif, concrète, que Gemini peut appliquer en choisissant l'action, les instants ou le titre (« Ne choisis pas… », « Le titre doit… »), avec origine et compteur `vue N fois`. Si l'erreur existe déjà, incrémente le compteur et précise la règle au lieu d'en ajouter une. Fusionne les doublons ; au-delà de 40 règles, retire les plus faibles. Ne touche pas aux règles E (ligne éditoriale d'Alix). Ajoute une ligne datée au journal (sous le marqueur).
- `reglages` : seulement si la même erreur chiffrée revient au moins 2 fois (ex. ralenti trop long 2 fois → `ralenti_avant_s` plus bas ; ralenti en rampe des compils trop long → `rampe_avant_s`/`rampe_apres_s`). Une valeur hors bornes est ramenée dans les bornes.
- `retours_traites` : les `id` des retours d'Alix que tu as digérés.

## Décision à pousser
Écris `juge/inbox/<AAAAMMJJ-HHMMSS>.json` (heure UTC) :
```json
{
 "verdicts": [
  {"id": "0006-19_12_2026-Sport", "verdict": "ok", "raison": "Dunk de Sarr bien visible, titre juste."},
  {"id": "0007-19_12_2026-Sport", "verdict": "v2", "raison": "Ralenti centré trop tôt et faute dans le titre.",
   "consignes_v2": {"impact": 412.6, "titre": "SARR CLAQUE SUR LA TÊTE DE GOBERT", "mot": "CLAQUE"}},
  {"id": "0008-19_12_2026-Sport", "verdict": "non", "raison": "Plan large, on ne voit pas le contre."}
 ],
 "retours_traites": ["0005-18_12_2026-Sport:effet:20261218190000"],
 "reglages": {"ralenti_avant_s": 0.7},
 "consignes_md": "# Consignes de montage apprises — Le Lobby SPORT\n…\n<!-- fin des consignes -->\n…"
}
```
Puis : `git add juge/inbox/ && git commit -m "juge: <résumé>" && git push -u origin HEAD`. Le workflow `juge.yml` applique la décision sur `main` (immédiatement au push, sinon dans les 30 min), remonte les V2 sans Gemini et envoie à Alix ce qui est prêt.

Termine par un résumé court : verdicts, règles ajoutées ou renforcées, réglages changés.

## Série Top 50 (format `top50`) : mode auto depuis le 26/12/2026
Alix ne valide plus rien (`config.json`, bloc `auto`). **Ton verdict publie** : la vidéo part sur Instagram à 20 h (Paris), sans autre regard que le tien. Un passage par jour, une vidéo à juger en général. Son mot d'ordre : sois regardant sur le montage ; s'il n'y a rien d'assez bon, on ne poste pas.

### 1. Juger
Regarde `_planche.jpg`, puis le mp4 lui-même (`ffmpeg`) : une image toutes les 2 s, et les 3 premières secondes de près. Question unique : **Alix l'aurait-il validé, à côté du n°3 (Marchand) et du n°4 (Riner) ?** Il faut OUI à chaque ligne :
- plein écran 9:16 qui suit l'athlète. Une archive vraiment floue (moins de 480 lignes) peut rester en `moyen` ou `entier` ;
- l'image d'ouverture accroche : l'athlète ou l'action, jamais un plateau TV, un générique, un plan vide ;
- chaque action se comprend, du début du geste au résultat, au moins 5 s, et on voit l'écart avec l'adversaire ;
- le commentateur s'enflamme, ses phrases vont au bout, et les plus fortes sont écrites à l'écran, sans faute et au bon moment ;
- pas de temps mort de plus de 3 s, pas de suite de supporters, pas d'interview ni de voix off de reportage qui prend la place de l'action ;
- la fin tombe sur l'image la plus forte ; titre, numéro et légende sont exacts ; aucun mot coupé au bord.

### 2. Décider
- `ok` : tout est OUI. Tu peux corriger `legende`.
- `monte` : le moment est bon, le montage ne l'est pas. Lance **le monteur** : un sous-agent sur le modèle **Sonnet** (`model: "sonnet"`, demande explicite d'Alix), avec pour consigne « Suis docs/monteur-claude.md du dépôt sport pour le post <id> » et la liste précise de tes reproches. Pas d'outil de sous-agent : fais le montage toi-même. Contrôle ensuite SA vidéo avec la même grille ; un seul aller-retour de corrections. Toujours pas au niveau : ne rends aucun verdict sur ce post si la source est bonne (il ne partira pas, et tu le reprendras demain), `non` sinon.
- `non` : la source est inutilisable (pas d'action, pas de commentaire, image illisible). Le moment **sort de la liste** et les suivants avancent d'un cran.
- Pas de `v2` pour un Top 50.

### 3. Pousser un `monte`
Fichiers sur ta branche : `juge/montages/<id>.mp4`, `<id>_cover.jpg`, `<id>_planche.jpg` (moins de 95 Mo). Dans la décision :
`{"id": "…", "verdict": "monte", "raison": "…", "montage": {ce que `moteur.py monter` a affiché}, "titre": ["l1", "l2", "l3"], "legende": "facultatif"}`.
`git add juge/inbox juge/montages`, un seul commit, un seul push. Vérifie 3 min après que le post est passé à `valide` dans `state/posts.json` sur `main` ; sinon lis le journal de `juge.yml`.

### Retour à la validation d'Alix
`auto.actif` à `false` dans `config.json` : les Top 50 repartent directement sur Telegram (`a_valider`) et le juge ne les traite plus.
