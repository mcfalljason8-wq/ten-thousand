# 10,000

The dice game, for 2 to 6 people or computer players, on one PC or over a network.

- **Play:** double-click `dist\TenThousand.exe`, or run `python main.py` (it uses the project's `.venv` by itself).
- **Keys:** Space rolls, Enter or B banks, A picks the best dice, S goes for the straight when offered, 1-6 picks a die by its face, Esc pauses, F11 full screen.
- **Build the exe:** `powershell -ExecutionPolicy Bypass -File build.ps1`
- **Test:** `.venv\Scripts\python -m pytest`

## Network play

One PC chooses **Network play > Host a game**. The others choose **Network play** and join from the list, or type the
address the host's screen shows. Everyone needs the same version.

- The first time you host, Windows Firewall asks for permission. Allow private networks.
- Games on the same local network appear by themselves. The game uses port 47810 (TCP for playing, UDP for finding games).
- To play over the internet, use a VPN such as Tailscale and join by its address, or forward TCP port 47810 to the host.
- The connection is not encrypted and has no password, so only host on networks you trust.

### Updating over the network

When someone with an older exe (1.3.0 or later) joins a newer host, they are offered the host's version. If they accept,
it is copied over, checked, swapped in, and the game restarts and joins again.

Only exes signed with the author's private key are accepted. `build.ps1` signs each build with
`%APPDATA%\TenThousand-signing\private.key`, which is not part of this project. Keep a backup and never share it:
anyone who has it can make updates that every copy trusts, and without it no more updates can be made this way.
Raise `VERSION` in `tenthousand/__init__.py` for every release.

| File | What it does |
|---|---|
| `tenthousand/rules.py` | Scoring and house rules |
| `tenthousand/game.py` | Turns, busting, banking, final round |
| `tenthousand/records.py` | All-time records |
| `tenthousand/net.py`, `lobby.py` | Network play and its screens |
| `tenthousand/update.py`, `tools/sign.py` | Updating from the host, and signing builds |
| `tenthousand/ai.py` | Computer player |
| `tenthousand/dice3d.py` | Dice drawing and throw motion |
| `tenthousand/ui.py`, `app.py` | Screens |
| `tools/make_assets.py` | Regenerates sounds, textures and icon |

Players, rules and sound settings are saved in `%APPDATA%\TenThousand\settings.json`, and records in `records.json` next to it.
