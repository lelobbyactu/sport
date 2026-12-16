# Le Lobby SPORT — pipeline automatique (sans Claude, Mac éteint)

sourcing (30 min) → production (3×/jour) → Telegram (✅/❌/🎨) → publication Zernio aux créneaux.

| Étape | Script | Workflow | Coût |
|---|---|---|---|
| Vidéos des chaînes officielles (RSS) + vues (API YouTube) + buzz Reddit | `scripts/sourcing.py` | `sourcing.yml` | 0 € |
| Choix des actions, type, instant d'impact, titre, légende | `scripts/analyse.py` (Gemini Flash, palier gratuit) | `production.yml` | 0 € |
| Téléchargement + montage (recettes ffmpeg, DA SPORT) | `scripts/produire.py`, `scripts/montage.py` | `production.yml` | 0 € |
| Validation + publication | `scripts/bot.py` | `bot.yml` (toutes les 10 min) | 0 € |

Réglages : `config.json` (chaînes, créneaux, comptes Zernio, DA).
Secrets du dépôt : `YOUTUBE_API_KEY`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ZERNIO_API_KEY`.
Retours « effet raté » / « titre nul » : `state/retours.json` (servent à ajuster les recettes de `montage.py`).
