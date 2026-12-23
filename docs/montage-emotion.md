# Le montage de référence : n°3 Marchand (version 2, 64 s)

Alix, 23/12/2026 : « très bon exemple de ce que je cherche », niveau et qualité visés. But : le reproduire automatiquement sur GitHub.
Code de référence (écrit à la main, chemins locaux) : `docs/reference/marchand/` (`montage.py` = rendu, `plans.py` = plan de montage).

## Structure
1. Accroche (0 à 2,5 s) : visage concentré de l'athlète avant la course, titre, battement de cœur.
2. Le duel principal, commentaire d'origine : contexte (« à 50 m de la fin, il est derrière »), phrase qui claque en vert, arrivée.
3. Les autres actions, une par une : 7 à 9 s chacune (5 s minimum), on voit l'écart avec les adversaires, le geste final, la phrase entière du commentateur ; compteur « OR 1/4 » au moment où il touche.
4. Fin : « 4 MÉDAILLES D'OR », la médaille puis le sourire, hymne, fondu.

## Règles
- Plein écran 9:16, cadre qui suit l'action image par image (recadrage serré même si tout n'est pas visible). Source 1080p.
- Petits textes de contexte dans la DA (blanc, mot fort en vert) ; pas de sous-titres complets.
- Pas d'enchaînement de supporters, pas de « boum » sur le geste, pas de coups de zoom pendant les actions.
- Sans musique : Alix pose la sienne (mode émotion) dans Instagram.

## Automatisation : ce qui marche déjà, ce qui manque
Déjà dans le montage automatique : consignes P1 à P3 et C4 (`memoire/consignes.md`), plein écran plus souvent (`cadrage.py`).
Manque pour atteindre ce niveau : plusieurs sources par moment, choix plan par plan avec cadrage image par image, textes de contexte.
Piste : un « plan de montage » en JSON (comme `plans.py`), écrit par Claude, rendu par GitHub avec ce moteur.
