# Consignes de montage apprises — Le Lobby SPORT

Ce fichier est la mémoire du montage. Le juge Claude le réécrit après chaque refus ou V2, et après chaque retour d'Alix sur Telegram (❌ / 🎨 / 🏷️ + phrase). La production le relit à chaque montage : tout ce qui est au-dessus de la ligne « fin des consignes » est ajouté tel quel aux consignes de Gemini (choix des actions, timings, titres, légendes). Les réglages chiffrés (durées, ralenti, zoom) sont dans `memoire/reglages.json`.

Format d'une règle : `- [ID] règle à l'impératif, concrète et vérifiable. (origine : post ou retour Alix, date ; vue N fois)`. Les retours d'Alix priment sur l'avis du juge.

## Ligne éditoriale (fixe, posée par Alix)
- [E1] Le compte raconte les ÉMOTIONS du sport : l'action doit faire réagir (dunk, contre, panier décisif, geste fou, célébration). Référence de montage : les reels Insta de l'équipe de France de foot. (Alix, 18/12)
- [E2] Public français : à spectacle égal, préférer un joueur français. (Alix, 17/12)
- [E3] Les edits sortent sans musique (Alix ajoute le son tendance dans l'app) : le son d'ambiance du match suffit. (Alix, 18/12)

## Choix des actions
- [S1] Ne jamais choisir un moment des 25 dernières secondes d'un résumé : c'est le tableau du score final, pas une action. (post 0004, 18/12 : edit de 0,9 s sur le tableau « FINAL 122-115 » ; vue 1 fois)
- [S2] Ne retenir que des actions filmées d'assez près pour qu'on voie le joueur et le geste ; un plan très large où les joueurs sont minuscules ne marche pas en vertical. (posts 0005 18/12, 0012 19/12 ; vue 2 fois)
- [S3] Ne choisis pas un tir à 3 points filmé en plan large : le tireur est minuscule et on ne voit pas le ballon entrer dans le panier en vertical. Préfère dunks, contres et alley-oops près du cercle. (post 0012, 19/12 : trois points de Curry ; vue 1 fois)

## Timings
- [T1] Le direct doit montrer le geste final en entier (ballon dans le cercle), jamais une coupe juste avant. Pour un tir, le direct va jusqu'au ballon dans le filet, pas seulement jusqu'au lâcher. (17/12, post 0012 19/12 ; vue 2 fois)
- [T2] Le replay doit être un angle plus serré que le direct. Un replay filmé de derrière le panier, de loin, où les joueurs sont minuscules : mets `replay` à null et ralentis le direct. (post 0010, 19/12 ; vue 1 fois)
- [T3] La réaction doit venir de la même action (même chrono au tableau, juste après le geste) et montrer de préférence l'auteur du geste ; jamais un autre joueur à un autre moment du match. (post 0012, 19/12 : réaction d'Al Horford à 7:25 sur un tir de Curry à 8:31 ; vue 1 fois)

## Titres et légendes
- [L1] Titre en français correct : verbes conjugués et orthographe exacte (« CLAQUE », pas « CLAC »). (post 0005, 18/12 ; vue 1 fois)
- [L3] Varie les verbes du titre : pas deux titres du même jour avec le même verbe surligné (« S'ENVOLE » deux fois le 19/12), et pas d'image bancale (« S'ENVOLE AU PLAFOND »). (posts 0010-0011, 19/12 ; vue 1 fois)
- [L2] Pas de hashtag d'un joueur absent de l'action (#Wemby sur un match Hawks-Nuggets). (post 0005, 18/12 ; vue 1 fois)

## Cadrage et rendu
- [C1] La vidéo doit occuper l'écran : pas de grande bande noire vide sous la vidéo. (posts 0001-0005, 17-18/12)
- [C2] Éviter que les bandeaux de la chaîne TV (score, tweets défilants) soient au centre de l'image.

<!-- fin des consignes -->

## Journal du juge (non envoyé à Gemini)
- 18/12 : fichier créé à partir des posts 0001 à 0005 (deux derniers jugés catastrophiques par Alix).
- 19/12 : posts 0009-0012 jugés : 0009 ok (Gobert, dunk lisible), 0010 v2 (replay de derrière le panier inutilisable, titre bancal), 0011 ok, 0012 non (trois points de Curry en plan large, réaction hors sujet). Ajout S3, T2, T3, L3 ; S2 et T1 renforcées.
