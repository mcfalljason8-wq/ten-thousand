# 10,000

The dice game, for 2 to 6 people or computer players on one PC.

- **Play:** double-click `dist\TenThousand.exe`, or run `python main.py` (it uses the project's `.venv` by itself).
- **Keys:** Space rolls, Enter or B banks, A picks the best dice, S goes for the straight when offered, 1-6 picks a die by its face, Esc pauses, F11 full screen.
- **Build the exe:** `powershell -ExecutionPolicy Bypass -File build.ps1`
- **Test:** `.venv\Scripts\python -m pytest`

| File | What it does |
|---|---|
| `tenthousand/rules.py` | Scoring and house rules |
| `tenthousand/game.py` | Turns, busting, banking, final round |
| `tenthousand/records.py` | All-time records |
| `tenthousand/ai.py` | Computer player |
| `tenthousand/dice3d.py` | Dice drawing and throw motion |
| `tenthousand/ui.py`, `app.py` | Screens |
| `tools/make_assets.py` | Regenerates sounds, textures and icon |

Players, rules and sound settings are saved in `%APPDATA%\TenThousand\settings.json`, and records in `records.json` next to it.
