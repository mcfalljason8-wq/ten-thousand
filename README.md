# 10,000

The dice game, Dominoes, and the card games Rummy, Texas Hold 'Em and Spades, for 2 to 6 people or computer players, on a Windows PC, an Android phone, or several of them over the internet.

**[Download TenThousand.exe](https://github.com/mcfalljason8-wq/ten-thousand/releases/latest/download/TenThousand.exe)**
and double-click it. There is nothing to install. Put it in a folder of your own, such as Documents, so it can update
itself. The exe is not code-signed, so Windows may warn about an unknown publisher the first time:
choose **More info > Run anyway**.

**[Download TenThousand.apk](https://github.com/mcfalljason8-wq/ten-thousand/releases/latest/download/TenThousand.apk)**
for a 64-bit phone with Android 10 or newer. Open it on the phone and allow the install when Android asks. Phones and PCs
can play each other.

- **Computer players:** easy banks early, medium takes a chance now and then, and hard plays the odds and gambles when
  it pays.
- **A show around every game:** the players are introduced before it, and the best three step onto a podium after it.
- **Free roll:** play alone and keep rolling until you bust, to see how many points you can build up.
- **Rummy:** not Gin, but a family's house rules, with easy, medium or hard computer players. Lay down runs, play off
  anyone's, dig into the discard path, and call a rummy on the board. **Rules** in the game explains all of it.
- **Dominoes:** Block, Draw, Cross, All Fives, and Fives and Threes, for 2 to 5 players,
  with partners and calling muggins if you like.
- **Spades:** two against two, with nil, blind nil and bags, to 500. Jokers are a house rule you can switch on.
- **Emojis:** animated, with sound, in the chat and over the table. The server hands them out.
- **Texas Hold 'Em:** casual, where the last one with chips wins, or pro, online: buy in from a purse that lasts
  for a month, with your own blinds, ante and pot limit, and leave with your chips at any time. Everyone gets chips every
  day, and more for the first casual win of the day against easy, medium and hard computers. On the 1st whoever has
  the most chips is announced as the champion of the month, and everyone starts again. The server keeps this in `purses.json`.
- **Looking on:** **Watch** in the lobby shows any game that is under way, without anybody's cards.
- **Shaking the dice:** on a phone, shake it. On a PC, hold the mouse button on the felt, shake, and let go. The buttons
  still work as well.
- **Keys in 10,000:** Space rolls, Enter or B banks, A picks the best dice, S goes for the straight when offered, 1-6 picks a die by its face, Esc pauses, F11 full screen.
- **Updates:** when it starts, the game asks GitHub whether there is a newer version, and offers it if so. Nothing is
  downloaded unless you click **Update now**. The download is checked against the SHA-256 GitHub lists for it.

## Android from source

The phone runs the same rules, turns and online play; `tenthousand/mobile.py` has its screens and `android/` the app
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

## Playing online

Someone in the group runs the server program; everyone else needs only the game. Choose **Play online**, then **I am new
here**, and make an account: a name, a password, the server's address and the family code. The code is only needed for
that. The game then stays signed in on that device and does not keep the password.

The lobby is always open. It shows who is online, which games there are, and a chat. **Invite** asks someone to play and
starts a game for the two of you; **New game** starts one that anybody can join. Either can be any of the games. You are online whenever the game is
running, so an invitation also reaches you on the home screen or while you play alone, but not when the game is closed or
a phone shows another app. Whoever started a game can add computer players. The server rolls all the dice and
deals the cards.

If you lose the connection the game reconnects by itself. After 45 seconds away the computer plays for you until you are
back. You can also go on with your seat on another device: signing in there takes over. The server and the games talk to
each other as long as their `PROTOCOL` number is the same, whatever their version. Rummy needs 2.0.0 or newer on both sides.

### Running the server

1. Build it with `powershell -ExecutionPolicy Bypass -File build-server.ps1` and copy `dist\TenThousandServer.exe` to a
   folder of its own on a computer that stays on. (Or run `python -m tenthousand.server` from source.)
2. Start it. The first time it writes `server.json` there, with the port (47820), the address it listens on and a new
   family code. Change them if you like and start it again. The code needs at least 8 characters. Anyone who has it can
   make an account; changing it does not affect the accounts there are.
3. Give it a public name. With a Cloudflare tunnel, add a public hostname with the service `http://localhost:47820`.
   Opening that name in a browser then shows `10,000 server` and its version.

Accounts are in `accounts.json` beside the server. Keep that file when you replace the server program, and include it in
your backups. Passwords are in there only as salted scrypt hashes. These commands, from the server's folder, also work
while it is running:

    .\TenThousandServer.exe people             who has an account
    .\TenThousandServer.exe reset "Name"       a new password for someone who forgot theirs
    .\TenThousandServer.exe remove "Name"      take an account away
    .\TenThousandServer.exe chips 1000         how many chips everyone gets a day for the pro poker tables

The server can also hand out pictures for dice and for the back of cards, to everybody or to some. Put them in a folder `skins` beside
the server, with a file `skins.json` that says who may use which. A picture is a PNG, 32 to 512 pixels
wide. A square one is for dice, best with a transparent background; the pips are always drawn on top of it. One shaped like
a card, 5 by 7, is for the back of cards,
and one twice as high as wide for the back of dominoes:

    {"star": {"name": "Star", "picture": "star.png", "for": ["Ann", "Bob"]},
     "moon": {"name": "Moon", "picture": "moon.png", "for": "everybody"},
     "waves": {"name": "Waves", "picture": "waves.png", "for": "everybody"}}

With `"large": "star-large.webp"` an entry can name a second, large picture (PNG or WebP, up to 1600 pixels wide and high and
700 kB). It is shown when the players are introduced before a game and on the podium after it, and need not be square.

Avatars, the pictures next to someone's name in the lobby, in the chat and in the list of players, have a file of their own,
`avatars.json`, in the same folder and written the same way. They are square, best with a transparent background and hardly
any empty margin, as they are shown small. They are never put on dice, and pictures for dice are never avatars. Each
picture needs an id of its own across both files. Without an avatar a plain die in one's own colors stands there.

Sets of pictures can be won: one for each level of each game, for whoever beats the computer at that level once while signed
in. `rewards.json`, in the same folder, names the pictures of each set. `cards` are for the back of cards, `dice` for dice,
`bone` for the back of dominoes, and `face` stands next to a name; any of them may be missing, and each can have a large one as well:

    {"rummy": {"easy": {"cards": "e-cards.png", "dice": "e.png", "face": "e-face.png", "dice-large": "e-large.webp"},
               "hard": {"cards": "h-cards.png"}}}

The games are `dice` (that is 10,000), `rummy`, `holdem` and `domino`, the levels `easy`, `medium` and `hard`. Who has won what is in
`wins.json` beside the server. Wins count as well while a set has no pictures yet: whoever won it gets them once they are there.
Players see their sets under Rewards, on the first screen.

A folder `banners` beside the server can have other pictures of the games for the first screen: WebP, PNG or JPEG, 16 by 9, 320 to
2000 pixels wide and of 700 kB at most; the one of DreadKin is 3 by 1. The name of a file starts with that of the game, as in `Rummy Banner.webp`. With "Coming
Soon" in the name, as in `Spades (Coming Soon) Banner.webp`, the game stays closed for everyone who is signed in, until that file
is taken away. Then the newest other picture for the game is shown, or the one that is part of the game. Devices notice within
seconds, and keep what they were told while they are not connected.

A folder `emojis` beside the server holds animated emojis for the chat and the table. Each has a folder of its own, and the name of
that folder is the name of the emoji. In it are a sheet with all of its pictures as squares, from left to right and top to bottom (PNG or
WebP, 3 MB at most), its sound if it has one (OGG or WAV, 1 MB at most), and a text file that may say `Frame size: 256 x 256`, `Frames: 12`
and `Frame duration: 200 ms`. Without that it takes squares of 256, all of them, and 100 ms. It may last 10 seconds.
With a line like `Limited edition unlock: January 1, 2027` in that text file, or with a first and a last day, only those who are signed in
on such a day, by the clock of the server, get the emoji. It is theirs for good, they are shown a little show about it, and everyone sees it
when they use it. Who got one is in `gifts.json` beside the server, under the name of the folder, so that name has to stay.
With a line like `Only for: Ann, Bo` in any text file in the folder, only those accounts can use the emoji. Everyone sees it when they do.

Saving `skins.json`, `avatars.json` or `rewards.json` is enough for the server to read them again. Players choose a picture where they choose
the colors of their dice, or next to their name before a game of Rummy, and everyone at the table sees it. They choose an
avatar under Account, in the lobby or in the room before a game.

Too many wrong passwords or codes, from one address or for one name, are refused for ten minutes.

The server itself does not encrypt: the tunnel or another proxy in front of it does. By default only programs on the same
computer can reach it directly. Chat is kept in memory and never saved. `server.log` has names, addresses that were
turned away, and connection times.

| File | What it does |
|---|---|
| `tenthousand/rules.py` | Scoring and house rules |
| `tenthousand/game.py` | Turns, busting, banking, final round |
| `tenthousand/records.py` | All-time records of both games |
| `tenthousand/net.py`, `lobby.py` | Playing online: the connection and its screens |
| `tenthousand/server.py`, `match.py` | The server, and a game as the server sees it |
| `tenthousand/accounts.py` | Names, passwords and signed-in devices, on the server |
| `tenthousand/update.py` | Updating from GitHub releases |
| `tenthousand/ai.py` | Computer players of 10,000 (easy, medium, hard) |
| `tenthousand/domino.py`, `domino_ai.py`, `domino_match.py`, `domino_table.py` | Dominoes: its rules, computer players, online game and table |
| `tenthousand/rummy.py`, `rummy_ai.py`, `rummy_match.py`, `rummy_table.py` | Rummy: its rules, computer players (easy, medium, hard), online game and table |
| `tenthousand/dice3d.py` | Dice drawing and throw motion |
| `tenthousand/ui.py`, `app.py`, `home.py` | Screens; the home screen with every game on it |
| `tenthousand/mobile.py`, `android/` | The Android version |
| `tools/make_assets.py` | Regenerates sounds, textures and icon |

Players, rules, sound and server settings are saved in `%APPDATA%\TenThousand\settings.json`, and records in `records.json` next to it.
