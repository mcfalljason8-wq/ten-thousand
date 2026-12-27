# 10,000

The dice game, for 2 to 6 people or computer players, on a Windows PC, an Android phone, or several of them over a network.

**[Download TenThousand.exe](https://github.com/mcfalljason8-wq/ten-thousand/releases/latest/download/TenThousand.exe)**
and double-click it. There is nothing to install. Put it in a folder of your own, such as Documents, so it can update
itself. The exe is not code-signed, so Windows may warn about an unknown publisher the first time:
choose **More info > Run anyway**.

**[Download TenThousand.apk](https://github.com/mcfalljason8-wq/ten-thousand/releases/latest/download/TenThousand.apk)**
for a 64-bit phone with Android 10 or newer. Open it on the phone and allow the install when Android asks. Phones and PCs
can play each other. Keep the game open on the phone during a network game.

- **Free roll:** play alone and keep rolling until you bust, to see how many points you can build up.
- **Keys:** Space rolls, Enter or B banks, A picks the best dice, S goes for the straight when offered, 1-6 picks a die by its face, Esc pauses, F11 full screen.
- **Updates:** when it starts, the game asks GitHub whether there is a newer version, and offers it if so. Nothing is
  downloaded unless you click **Update now**. The download is checked against the SHA-256 GitHub lists for it.

## Android from source

The phone runs the same rules, turns and network play; `tenthousand/mobile.py` has its screens and `android/` the app
around them. `python tools/phone.py` shows it in a window on a PC. Pushing the `android` branch builds the app on GitHub
and plays it on emulators (`tools/try_android.py`). The release APK it makes is unsigned: sign it with the same key every
time, or phones will refuse the update. The key is not part of this project.

## From source

Needs Python 3.13. Source copies do not update themselves.

- **Set up:** `python -m venv .venv`, then `.venv\Scripts\python -m pip install -r requirements.txt`
- **Run:** `python main.py` (it uses the project's `.venv` by itself)
- **Build the exe:** `powershell -ExecutionPolicy Bypass -File build.ps1`
- **Test:** `.venv\Scripts\python -m pytest`
- **Release:** raise `VERSION` in `tenthousand/__init__.py`, build, and publish a GitHub release tagged `v` + that version
  with `TenThousand.exe` and the signed `TenThousand.apk` attached. Copies in use find it the next time they start.

## Network play

One PC chooses **Network play > Host a game**. The others choose **Network play** and join from the list, or type the
address the host's screen shows. Everyone needs the same version.

- The first time you host, Windows Firewall asks for permission. Allow private networks.
- Games on the same local network appear by themselves. The game uses port 47810 (TCP for playing, UDP for finding games).
- To play over the internet, use a VPN such as Tailscale and join by its address, or forward TCP port 47810 to the host.
- The connection is not encrypted and has no password, so only host on networks you trust.

| File | What it does |
|---|---|
| `tenthousand/rules.py` | Scoring and house rules |
| `tenthousand/game.py` | Turns, busting, banking, final round |
| `tenthousand/records.py` | All-time records |
| `tenthousand/net.py`, `lobby.py` | Network play and its screens |
| `tenthousand/update.py` | Updating from GitHub releases |
| `tenthousand/ai.py` | Computer player |
| `tenthousand/dice3d.py` | Dice drawing and throw motion |
| `tenthousand/ui.py`, `app.py` | Screens |
| `tenthousand/mobile.py`, `android/` | The Android version |
| `tools/make_assets.py` | Regenerates sounds, textures and icon |

Players, rules and sound settings are saved in `%APPDATA%\TenThousand\settings.json`, and records in `records.json` next to it.
