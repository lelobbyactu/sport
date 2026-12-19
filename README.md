# Le Lobby SPORT — pipeline automatique (sans Claude, Mac éteint)

sourcing (30 min) → production (3×/jour) → garde-fous → **juge Claude** (ok / v2 / non) → Telegram (✅/❌/🎨) → publication Zernio aux créneaux.

Le juge Claude (`docs/juge-claude.md`) apprend : après chaque refus, V2 ou retour d'Alix, il réécrit `memoire/consignes.md` (relu par Gemini à chaque analyse) et `memoire/reglages.json` (relu par le montage).

| Étape | Script | Workflow | Coût |
|---|---|---|---|
| Vidéos des chaînes officielles (RSS) + vues (API YouTube) + buzz Reddit | `scripts/sourcing.py` | `sourcing.yml` | 0 € |
| Choix des actions, type, instant d'impact, titre, légende | `scripts/analyse.py` (Gemini Flash, palier gratuit) | `production.yml` | 0 € |
| Téléchargement + montage (recettes ffmpeg, DA SPORT) | `scripts/produire.py`, `scripts/montage.py` | `production.yml` | 0 € |
| Garde-fous sans IA + planches pour le juge | `scripts/controle.py` | `production.yml` | 0 € |
| Juge Claude : verdicts, V2, mémoire de montage | `docs/juge-claude.md`, `scripts/juge.py` | tâche Claude planifiée + `juge.yml` | 0 € (abonnement Claude) |
| Validation + publication | `scripts/bot.py` | `bot.yml` (toutes les 10 min) | 0 € |

Réglages : `config.json` (chaînes, créneaux, comptes Zernio, DA).
Secrets du dépôt : `YOUTUBE_API_KEY`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ZERNIO_API_KEY`.
Retours d'Alix (clics + phrase facultative en réponse au bot) : `state/retours.json`, digérés par le juge en consignes.
