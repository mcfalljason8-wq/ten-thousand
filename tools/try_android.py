"""Plays the installed debug app on an emulator or phone over adb, alone and, through a
server on this PC, against the PC version, saving screenshots.    python tools/try_android.py <folder>"""
import os
import random
import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", APPDATA=str(Path("pc-data").resolve()))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tenthousand import app as A  # noqa: E402
from tenthousand import holdem as H  # noqa: E402
from tenthousand import holdem_table as HT  # noqa: E402
from tenthousand import domino_table as DT  # noqa: E402
from tenthousand import rummy_table as T  # noqa: E402
from tenthousand import spades_table as GT  # noqa: E402
from tenthousand.emojis import Folder  # noqa: E402
from tenthousand.ui import BRASS  # noqa: E402
from tenthousand import server as S  # noqa: E402
from tests import test_domino_net as DN  # noqa: E402
from tests import test_rummy_net as RN  # noqa: E402
from tests import test_spades_net as SN  # noqa: E402
from tests.test_net import CODE, Place, act, enter, state, tick  # noqa: E402

APP, OUT = "com.tenthousand.game", Path(sys.argv[1])
PC = []                 # PC copies that have to keep running while we wait


def adb(*args, binary=False):
    done = subprocess.run(["adb", *args], capture_output=True, timeout=60)
    return done.stdout if binary else done.stdout.decode("utf-8", "replace")


def rest(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for pc in PC:
            tick(pc, dt=.02)
            if isinstance(pc.scene, A.Table):
                act(pc.scene)
            elif isinstance(pc.scene, T.RummyTable):
                RN.act(pc)
            elif isinstance(pc.scene, DT.DominoTable):
                DN.act(pc, random)
            elif isinstance(pc.scene, GT.SpadesTable):
                SN.act(pc, random)
            elif isinstance(pc.scene, HT.HoldemTable) and pc.scene.mine:
                pc.scene.act(H.CALL if pc.scene.game.to_call else H.CHECK)
        time.sleep(.01)


def frame():
    """What was drawn last. The app empties the file before it writes it again, so ask until it is all there."""
    for _ in range(20):
        text = adb("exec-out", "run-as", APP, "cat", "files/frame.txt")
        if text.count("\n") > 3:
            break
        time.sleep(.05)
    return text


def screen(text=None):
    text = text or frame()
    labels = {}
    for line in text.split("\n")[1:]:
        kind, *a = line.split("\t")
        if kind == "T" and len(a) == 7:
            labels[a[6]] = float(a[0]), float(a[1]), a[4][:2] == "ff"
        elif kind == "N" and len(a) == 8:       # a picture of a game
            x, y, w, h = map(float, a[:4])
            labels[a[6]] = x + w / 2, y + h / 2, True
    return text.split("\n")[0], labels


def shot(name):
    rest(.4)
    (OUT / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", binary=True))
    print(f"{name}: {screen()[0]}", flush=True)


def wait(check, what, seconds=40):
    """check(labels) -> something true"""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        labels = screen()[1]
        found = check(labels)
        if found:
            return found, labels
        rest(.2)
    shot("stuck")
    print(sorted(labels), adb("logcat", "-d", "-t", "60", "*:S", "AndroidRuntime:E", "TenThousand:V", "python.stderr:V"),
          re.findall("mCurrentFocus.*|mFocusedApp.*", adb("shell", "dumpsys", "window")))
    raise SystemExit(f"never saw {what}")


def drawn(pattern, what, seconds=40):
    """Wait until something like this is drawn."""
    wait(lambda seen: re.search(pattern, frame(), re.M), what, seconds)


def tap(label, seconds=40):
    _, labels = wait(lambda seen: label in seen and seen[label][2], label, seconds)
    adb("shell", "input", "tap", *(str(round(v)) for v in labels[label][:2]))
    rest(.5)


def type_in(label, text, picture=None):
    """Tap label and type text. Emulated typing sometimes loses a key, so this checks what
    the app was given, and says so and types again if it was something else."""
    for _ in range(4):
        tap(label)
        for _ in range(20):             # the box opens in its own window
            rest(.5)
            if "mInputShown=true" in adb("shell", "dumpsys", "input_method"):
                break
        rest(1)
        for k in range(0, len(text), 6):    # a slow emulator takes a while to show it
            adb("shell", "input", "text", text[k:k + 6])
            rest(1)
        rest(1)
        if picture:
            shot(picture)
        adb("logcat", "-c")
        adb("shell", "input", "keyevent", "66")
        rest(1)
        got = re.findall(r"event text (.*)", adb("logcat", "-d", "-s", "TenThousand"))
        if got and got[-1].strip() == text:
            return
        print(f"emulator typed {got} instead of {text}", flush=True)
        if label not in screen()[1] and got:
            label = got[-1].strip()     # a name box shows what it was given
            label = label if label in screen()[1] else "•" * len(label)     # and a password box dots
    raise SystemExit(f"could not type {text}")


def play(seconds, stop=lambda: False):
    """Press whatever a player would for a while."""
    end, shots = time.monotonic() + seconds, 0
    while time.monotonic() < end and not stop():
        _, seen = screen()
        live = [t for t, (_, _, on) in seen.items() if on]
        bank = next((t for t in live if t.startswith("Bank ")), None)
        roll = next((t for t in live if t.startswith("Roll ") and t[5:].isdigit()), None)
        if "Play again" in seen:
            return
        if bank:
            shots += 1
            if shots == 1:
                shot("choosing")
            tap(bank, 3)
        elif "Roll your die" in live:
            tap("Roll your die", 3)
            if shots == 0:
                adb("shell", "sleep", ".3")
        elif roll and "Tap the dice to keep" not in seen:
            adb("shell", "input", "tap", *(str(round(v)) for v in seen[roll][:2]))
            rest(.3)
        elif "Best pick" in live:
            adb("shell", "input", "tap", *(str(round(v)) for v in seen["Best pick"][:2]))
            rest(.4)
        else:
            rest(.2)


def shake():
    """Move the emulated phone to and fro, as the game's own sensor code will feel it."""
    adb("logcat", "-c")
    for k in range(14):
        adb("emu", "sensor", "set", "acceleration", f"{24 if k % 2 else -24}:9.8:0")
        rest(.04)
    adb("emu", "sensor", "set", "acceleration", "0:9.8:0")
    return adb("logcat", "-d", "-s", "TenThousand").count("event shake")


def play_rummy(seconds, stop=lambda: False):
    """Draw, try to lay down, discard: enough to keep a game of Rummy going."""
    end, k, shots = time.monotonic() + seconds, 0, set()
    while time.monotonic() < end and not stop():
        text = frame()
        seen = screen(text)[1]
        live = [t for t, (_, _, on) in seen.items() if on]
        k += 1
        if "Next round" in live or "Play again" in live:
            shot("rummy-result")
            now = screen()[1]               # it may be gone by now, from the tap before
            for label in ("Next round", "Play again"):
                if label in now:
                    adb("shell", "input", "tap", *(str(round(v)) for v in now[label][:2]))
            rest(.8)
        elif "Draw" in live or "Play on" in live:
            adb("shell", "input", "tap", *(str(round(v)) for v in seen["Draw" if "Draw" in live else "Play on"][:2]))
            rest(.4)
        elif "Discard" in live:
            if "discard" not in shots:
                shots.add("discard")
                shot("rummy-discard")
            adb("shell", "input", "tap", *(str(round(v)) for v in seen["Discard"][:2]))
            rest(.4)
        elif any(t.startswith("Lay down what") or t.startswith("It plays") for t in seen):
            # My cards are the lowest on screen; select another one each time
            cards = [list(map(float, line.split("\t")[1:4])) for line in text.split("\n") if line.startswith("C\t")]
            if not cards:                   # only half of it was written yet
                continue
            low = max(c[1] for c in cards)
            mine = sorted((c for c in cards if c[1] > low - c[2] * .9 and c[2] > .8 * max(d[2] for d in cards)), key=lambda c: c[0])
            x, y, w = mine[k % len(mine)]
            adb("shell", "input", "tap", str(round(x - w * .4)), str(round(y + w * .3)))
            rest(.3)
            now = screen()[1]
            if "Lay down" in now and now["Lay down"][2]:
                adb("shell", "input", "tap", *(str(round(v)) for v in now["Lay down"][:2]))
                rest(.4)
            elif not now.get("Discard", (0, 0, False))[2]:     # more than one selected: take this one back
                adb("shell", "input", "tap", str(round(x - w * .4)), str(round(y + w * .3)))
                rest(.2)
        else:
            rest(.3)


def play_holdem(seconds, stop=lambda: False):
    """Check, call and now and then bet, hand after hand."""
    end, k, shots = time.monotonic() + seconds, 0, set()
    while time.monotonic() < end and not stop():
        seen = screen()[1]
        low = max((at[1] for at in seen.values()), default=0) - 60      # the buttons are below everything else
        live = [t for t, (_, y, on) in seen.items() if on and (y > low or t == "½ pot")]
        bet = next((t for t in live if t.startswith(("Bet ", "Raise to "))), None)
        call = next((t for t in live if t == "Check" or t.startswith(("Call ", "All in "))), None)
        go_on = next((t for t in live if t in ("Next hand", "See who wins", "Hurry up") or t.startswith("Buy in: ")), None)
        if "Play again" in live:
            return
        if bet and "½ pot" in live and "bet" not in shots:
            shots.add("bet")
            adb("shell", "input", "swipe", *(str(round(v)) for v in (*between(seen, .2), *between(seen, .6), 400)))
            rest(.4)
            shot("holdem-bet")
            continue
        if go_on == "Next hand" and "end" not in shots:
            shots.add("end")
            shot("holdem-end")
        label = bet if bet and k % 4 == 3 else call or go_on
        if label:
            k += 1
            adb("shell", "input", "tap", *(str(round(v)) for v in seen[label][:2]))
        rest(.4)


def play_domino(seconds, stop=lambda: False):
    """Tap a tile of mine, then its place; or take a tile, or knock."""
    end, k, shots = time.monotonic() + seconds, 0, set()

    def once(name):
        if name not in shots:
            shots.add(name)
            shot(name)

    def press_at(x, y):
        adb("shell", "input", "tap", str(round(x)), str(round(y)))
        rest(.4)
    while time.monotonic() < end and not stop():
        text = frame()
        seen = screen(text)[1]
        live = [t for t, (_, _, on) in seen.items() if on]
        label = next((t for t in ("Play again", "Next hand", "Take a tile", "Knock", "Play it") if t in live), None)
        if label == "Play again":
            return
        if label:
            once({"Next hand": "domino-result", "Take a tile": "domino-drawing", "Play it": "domino-picked"}.get(label, "domino-knock"))
            now = screen()[1]
            if label in now:
                press_at(*now[label][:2])
            continue
        lines = [line.split("\t") for line in text.split("\n")]
        brass = "78%02x%02x%02x" % BRASS
        places = [list(map(float, a[1:5])) for a in lines if a[0] == "B" and a[6] == brass]
        if places:                              # a tile was picked that fits in more than one place
            once("domino-places")
            x, y, w, h = places[0]
            press_at(x + w / 2, y + h / 2)
            continue
        tiles = [(float(a[1]), float(a[2]), float(a[3]), a[13]) for a in lines if a[0] == "M" and len(a) == 16 and a[6] != "-1"]
        if tiles and any(t.startswith("Your turn") or t.startswith("You start") for t in seen):
            low = max(y for _, y, _, _ in tiles)        # mine are the lowest; those that fit are not dim
            mine = [(x, y) for x, y, w, alpha in tiles if y > low - 2 * w and alpha == "255"]
            if mine:
                k += 1
                press_at(*mine[k % len(mine)])
                continue
        rest(.2)


def play_spades(seconds, stop=lambda: False):
    """Bid two, then tap one card after the other until one may be played."""
    end, k, shots = time.monotonic() + seconds, 0, set()

    def once(name):
        if name not in shots:
            shots.add(name)
            shot(name)
    while time.monotonic() < end and not stop():
        text = frame()
        seen = screen(text)[1]
        live = [t for t, (_, _, on) in seen.items() if on]
        label = next((t for t in ("Play again", "Next hand", "Look at my cards", "Bid 2", "Play it") if t in live), None)
        if label == "Play again":
            return
        if not label and "How many?" in seen:
            label = "2"
        if label:
            once({"Next hand": "spades-result", "Bid 2": "spades-bid", "Play it": "spades-picked"}.get(label, "spades-hand"))
            now = screen()[1]
            if label in now:
                adb("shell", "input", "tap", *(str(round(v)) for v in now[label][:2]))
            rest(.4)
            continue
        if any(t.startswith(("Your turn", "You lead", "You have no")) for t in seen):
            cards = [list(map(float, line.split("\t")[1:4])) for line in text.split("\n") if line.startswith("C\t")]
            if not cards:
                continue
            low, wide = max(c[1] for c in cards), max(c[2] for c in cards)      # mine are the lowest
            mine = sorted((c for c in cards if c[1] > low - c[2] and c[2] > .97 * wide), key=lambda c: (c[1], c[0]))
            x, y, w = mine[k % len(mine)]
            k += 1
            adb("shell", "input", "tap", str(round(x - w * .4)), str(round(y + w * .25)))
        rest(.3)


def emoji_for(place):
    """An emoji of four pictures, each with another color, and a second of sound."""
    import math
    import struct
    import wave
    pg, folder = A.pygame, Path("pc-data/emojis/Four Colors")
    folder.mkdir(parents=True, exist_ok=True)
    sheet = pg.Surface((512, 512), pg.SRCALPHA)
    for i, color in enumerate(((220, 40, 40), (40, 180, 60), (40, 80, 230), (240, 200, 60))):
        pg.draw.circle(sheet, color, (128 + 256 * (i % 2), 128 + 256 * (i // 2)), 120)
    pg.image.save(sheet, str(folder / "four_sheet.png"))
    with wave.open(str(folder / "four.wav"), "wb") as out:
        out.setparams((1, 2, 22050, 0, "NONE", ""))
        out.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 8))) for i in range(22050)))
    (folder / "README.txt").write_text("Frame size: 256 x 256\nFrames: 4\nFrame duration: 1000 ms")
    place.loop.call_soon_threadsafe(lambda: (setattr(place.server, "emojis", Folder(folder.parent)),
                                             place.server.emojis.tell(place.server.find("zoe"), place.server.gifts)))


def emoji_of_today(place):
    """One that only those get who are here today."""
    folder = Path("pc-data/emojis")
    shutil.copytree(folder / "Four Colors", folder / "Three Colors")
    (folder / "Three Colors" / "README.txt").write_text(
        f"Limited edition unlock: {date.today().isoformat()}\nFrame size: 256 x 256\nFrames: 3\nFrame duration: 1000 ms")
    place.loop.call_soon_threadsafe(place.server.check_skins)


def tap_emoji(least, name):
    """Tap the last emoji that is drawn, once there are so many."""
    def there(seen):
        return [line.split("\t") for line in frame().split("\n") if line.startswith("E\t") and line.count("\t") == 8][least - 1:]
    found = wait(there, name)[0][-1]
    shot(name)
    adb("shell", "input", "tap", str(round(float(found[1]))), str(round(float(found[2]))))
    rest(.3)


def between(seen, share):
    """A place on the slider: between − and +."""
    (x1, y1, _), (x2, y2, _) = seen["−"], seen["+"]
    return x1 + (x2 - x1) * share, (y1 + y2) / 2


def press(*wanted):
    """Tap a button of Android itself. False if there is none."""
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    page = adb("shell", "cat", "/sdcard/ui.xml")
    for text, x1, y1, x2, y2 in re.findall(r' text="([^"]*)"[^>]* bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', page):
        if text.lower() in wanted:
            adb("shell", "input", "tap", str((int(x1) + int(x2)) // 2), str((int(y1) + int(y2)) // 2))
            return True
    return False


def leave_dominoes():
    """From a game alone back to the first screen."""
    wait(lambda seen: "Scores" in seen or "Play again" in seen, "the table")        # before that, Back only ends the introduction
    if "Play again" not in screen()[1]:
        if "Menu" not in screen()[1]:
            adb("shell", "input", "keyevent", "4")
        else:
            tap("Menu")
        tap("End game, change setup")
    else:
        tap("Change setup")
    tap("Back")


def picture_for(place, name):
    """Lets someone wear a picture on their dice: an arrow up, red at its left and blue at its right.
    The same one is on the back of their cards."""
    folder, pg = Path("pc-data/for-dice"), A.pygame
    folder.mkdir(parents=True, exist_ok=True)
    s = pg.Surface((128, 128), pg.SRCALPHA)
    pg.draw.polygon(s, (220, 40, 40), [(64, 0), (0, 64), (32, 64), (32, 128), (64, 128)])
    pg.draw.polygon(s, (40, 80, 230), [(64, 0), (128, 64), (96, 64), (96, 128), (64, 128)])
    pg.image.save(s, str(folder / "arrow.png"))
    card = pg.Surface((250, 350))
    card.fill((240, 200, 60))
    card.blit(s, (61, 4))
    pg.image.save(card, str(folder / "arrow-cards.png"))
    bone = pg.Surface((200, 400))
    bone.fill((60, 200, 240))
    bone.blit(s, (36, 136))
    pg.image.save(bone, str(folder / "arrow-bone.png"))
    pg.image.save(pg.transform.smoothscale(s, (700, 500)), str(folder / "arrow-large.png"))
    pg.image.save(pg.transform.smoothscale(card, (750, 1050)), str(folder / "arrow-cards-large.png"))
    (folder / "skins.json").write_text(json.dumps({skin: {"name": "Arrow", "picture": f"{skin}.png",
                                                          "large": f"{skin}-large.png", "for": [name]}
                                                   for skin in ("arrow", "arrow-cards")}))
    (folder / "avatars.json").write_text(json.dumps({"arrow-face": {"name": "Arrow", "picture": "arrow.png", "for": [name]}}))
    (folder / "rewards.json").write_text(json.dumps({"holdem": {"hard": {
        "cards": "arrow-cards.png", "dice": "arrow.png", "face": "arrow.png", "cards-large": "arrow-cards-large.png", "dice-large": "arrow-large.png"}},
        "domino": {"easy": {"cards": "arrow-cards.png", "dice": "arrow.png", "face": "arrow.png", "bone": "arrow-bone.png"}}}))
    place.server.skins = S.Skins(folder)


def installed():
    return re.search(r"versionName=(\S+)", adb("shell", "dumpsys", "package", APP)).group(1)


def update_itself(apk):
    """A stand-in for GitHub offers a newer copy; the app fetches it and Android installs it."""
    print("updating from", installed(), flush=True)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = apk if "files" in self.path else json.dumps({"tag_name": "v98.0.0", "assets": [{
                "name": "TenThousand.apk", "size": len(apk), "digest": "sha256:" + hashlib.sha256(apk).hexdigest(),
                "browser_download_url": f"{base}files/v98.0.0/TenThousand.apk"}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)
    server = ThreadingHTTPServer(("", 0), Handler)
    base = f"http://10.0.2.2:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adb("shell", "appops", "set", APP, "REQUEST_INSTALL_PACKAGES", "allow")
    adb("shell", "am", "force-stop", APP)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity", "--es", "updates", base)
    tap("Update now", 60)
    end = time.monotonic() + 90
    while installed() != "98.0.0" and time.monotonic() < end:
        rest(1)
        if press("update", "install"):
            print("confirmed", flush=True)
    shot("updated")
    assert installed() == "98.0.0", installed()
    assert "Zoe" in adb("exec-out", "run-as", APP, "cat", "files/TenThousand/settings.json"), "players were lost"
    adb("shell", "am", "force-stop", APP)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    tap("10,000", 60)
    wait(lambda seen: "Zoe" in seen, "the players after the update", 60)
    print("updated to", installed(), flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    adb("shell", "settings", "put", "secure", "immersive_mode_confirmations", "confirmed")
    adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")     # of other programs
    adb("logcat", "-c")
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    adb("shell", "run-as", APP, "sh", "-c", "'mkdir -p files; touch files/watch'")
    wait(lambda seen: "Pick a game" in seen, "the first screen", 90)
    shot("home")
    for _ in range(6):                  # its own programs may be too slow for a cold emulator, and say so on top of ours
        rest(5)
        if not press("wait"):
            break
    tap("10,000")
    wait(lambda seen: "Start game" in seen, "the setup of 10,000")
    shot("setup")
    type_in("Player 1", "Zoe", "typing")
    wait(lambda seen: "Zoe" in seen, "the new name")
    tap("Computers & rules")
    shot("rules")
    tap("Players")
    tap("Start game")
    drawn("^G\t", "the introduction")
    for k in range(3):
        shot(f"versus{k}")
    tap("Roll your die")
    for k in range(3):
        shot(f"rolling{k}")
    play(45)
    shot("game")
    adb("shell", "input", "keyevent", "4")
    tap("Records")
    shot("records")
    tap("Back")
    tap("End game, change setup")
    tap("Free roll")
    wait(lambda seen: "Shake the phone, or tap Roll" in seen, "the free roll")
    print("jolts felt:", shake(), flush=True)
    shot("shaken")
    wait(lambda seen: "Shake the phone, or tap Roll" not in seen, "the dice thrown by shaking", 10)
    play(15)
    shot("free")
    adb("shell", "input", "keyevent", "4")
    tap("End game, change setup")

    print("rummy alone", flush=True)
    tap("Back")
    tap("Rummy")
    shot("rummy-setup")
    tap("Records")
    shot("rummy-records")
    tap("Back")
    tap("Medium")
    tap("Start game")
    rest(2)
    shot("rummy-versus")
    drawn("^C\t", "the cards on the table")
    shot("rummy-dealing")
    play_rummy(60)
    shot("rummy")
    adb("shell", "input", "keyevent", "4")
    tap("Rules")
    shot("rummy-rules")
    tap("Back")
    if "Resume" in screen()[1]:
        tap("Resume")
    if "Scores" in screen()[1]:
        adb("shell", "input", "keyevent", "4")
    tap("End game, change setup")
    tap("Back")

    print("dominoes alone", flush=True)
    tap("Dominoes")
    tap("Fives and Threes")
    shot("domino-setup")
    tap("Colors")
    shot("domino-colors")
    tap("Done")
    tap("Rules")
    shot("domino-rules")
    tap("Back")
    tap("Start game")
    rest(2)
    shot("domino-versus")
    drawn("^M\t", "the tiles")
    shot("domino-shuffle")
    play_domino(50)
    shot("domino")
    leave_dominoes()

    print("spades alone", flush=True)
    tap("Spades")
    drawn("^T\t.*\tJokers$", "the setup of Spades")
    switch = screen()[1]["Jokers"]
    adb("shell", "input", "tap", str(round(switch[0] + 568 * 1080 / 720)), str(round(switch[1] + 12)))
    rest(.5)
    shot("spades-setup")
    tap("200")
    tap("Start game")
    rest(2)
    shot("spades-versus")
    drawn("^C\t", "the cards of Spades")
    shot("spades-dealing")
    play_spades(60)
    shot("spades")
    adb("shell", "input", "keyevent", "4")
    tap("Rules")
    shot("spades-rules")
    tap("Back")
    if "Resume" in screen()[1]:
        tap("Resume")
    if "Scores" in screen()[1]:
        adb("shell", "input", "keyevent", "4")
        tap("End game, change setup")
    else:
        tap("Change setup" if "Change setup" in screen()[1] else "Menu")
        if "End game, change setup" in screen()[1]:
            tap("End game, change setup")
    tap("Back")

    print("hold 'em alone", flush=True)
    tap("Texas Hold ’Em")
    shot("holdem-setup")
    tap("Rules")
    tap("The hands")
    shot("holdem-hands")
    tap("Back")
    tap("500")
    tap("Start game")
    rest(2)
    shot("holdem-versus")
    drawn("^C\t", "the cards dealt")
    shot("holdem-dealing")
    play_holdem(60)
    shot("holdem")
    if "Play again" not in screen()[1]:
        adb("shell", "input", "keyevent", "4")
        rest(2)
    # the game may have ended just now
    tap("Change setup" if "Change setup" in screen()[1] else "End game, change setup")
    tap("Back")

    print("finding the server", flush=True)
    A.dice3d.render = lambda r, side, **k: A.pygame.Surface((4, 4))
    place = Place()
    picture_for(place, "Zoe")
    tap("Play online")
    tap("I am new here")
    type_in("at least 8 characters", "zoe-has-a-secret", "password")
    type_in("only needed this once", CODE)
    type_in("game.example.com", "github.com")       # a real certificate, but no game there
    shot("new-account")
    tap("Make account")
    wait(lambda seen: any("no 10,000 server" in t or "not running" in t for t in seen), "the encrypted connection to be made")
    shot("no-server")
    type_in("github.com", f"10.0.2.2:{place.port}")
    tap("Make account")
    wait(lambda seen: "New game" in seen, "the lobby")
    shot("lobby")

    print("PC opens a game, phone joins", flush=True)
    pc = A.App((320, 200))
    PC.append(pc)
    enter(pc, place, "PC")
    wait(lambda seen: pc.scene.where == "hall", "the PC to connect")
    wait(lambda seen: "PC" in seen, "the PC in the phone's lobby")
    pc.scene.new_game()
    for k in range(5):                  # joining has to work every time
        if k == 4:
            pc.scene.wire.invite("Zoe", pc.settings.rules)
            wait(lambda seen: "PC invites you to play" in seen, "the invitation")
            shot("invited")
        tap("Join")
        wait(lambda seen: "Waiting for PC to start…" in seen, "the PC's room")
        print("joined", k + 1, flush=True)
        if k < 4:
            tap("Leave")
    pc.scene.wire.talk("hello phone")
    wait(lambda seen: "hello phone" in seen, "the chat")
    type_in("Say something", "hello", "chatting")
    wait(lambda seen: ("Zoe", "hello") in pc.scene.wire.chat, "the phone's answer")
    drawn("^I\t.*\tarrow-face$", "the avatar next to the name")
    shot("joined")
    pc.scene.wire.say(t="start")
    wait(lambda seen: isinstance(pc.scene, A.Table), "the game")

    def turns():
        return isinstance(pc.scene, A.Table) and all(len(p.history) >= 2 for p in pc.scene.game.players)
    drawn("^I\t.*\tarrow\\+$", "the large picture in the introduction")
    shot("large-picture")
    tap("Roll your die")
    rest(2)
    shot("picture")
    drawn("^D\t.*\tarrow$", "the picture on the dice")
    play(300, turns)
    shot("against-pc")
    assert turns(), state(pc.scene)
    print(state(pc.scene))

    print("phone in a pocket, and back", flush=True)
    adb("shell", "input", "keyevent", "3")
    rest(75)                            # long enough for the computer to take over
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    wait(lambda seen: place.room.seats[1].person and not place.room.seats[1].cpu, "the phone back in its seat", 60)
    before = len(pc.scene.game.players[1].history)
    play(240, lambda: len(pc.scene.game.players[1].history) > before)
    shot("back-again")
    assert len(pc.scene.game.players[1].history) > before, state(pc.scene)
    pc.scene.end_for_all()
    wait(lambda seen: "Waiting for PC to start…" in seen, "the room after the game")
    tap("Leave")
    pc.scene.wire.leave()

    print("phone invites the PC", flush=True)
    wait(lambda seen: "in the lobby" in seen, "the PC in the lobby")
    tap("Invite")
    tap("10,000")
    tap("Invite and open")
    wait(lambda seen: pc.overlay == "invite", "the invitation on the PC")
    pc.answer_invite(True)
    tap("Add computer")
    wait(lambda seen: "PC" in seen and "computer" in seen, "the PC in the phone's game")
    shot("pc-joined")
    tap("Start game")
    wait(lambda seen: isinstance(pc.scene, A.Table), "the game on the PC")
    play(300, turns)
    shot("phone-runs")
    assert turns(), state(pc.scene)
    print(state(pc.scene))
    pc.scene.quit_game()
    adb("shell", "input", "keyevent", "4")
    tap("End game for everyone")
    tap("Leave")

    print("rummy against the PC", flush=True)
    wait(lambda seen: pc.scene.where == "hall", "the PC back in the lobby")
    tap("New game")
    tap("Rummy")
    shot("choosing-rummy")
    tap("Open game")
    wait(lambda seen: pc.scene.wire.rooms and pc.scene.wire.rooms[0]["game"] == "rummy", "the phone's game of Rummy")
    pc.scene.wire.join(pc.scene.wire.rooms[0]["room"])
    wait(lambda seen: "PC" in seen, "the PC in it")
    tap("Start game")
    wait(lambda seen: isinstance(pc.scene, T.RummyTable), "Rummy on the PC")
    drawn("^I\t.*\tarrow-cards\\+$", "the large card in the introduction")
    shot("rummy-large")
    drawn("^C\t.*\tarrow-cards$", "the picture on the cards")
    shot("rummy-backs")
    match = place.room.match
    play_rummy(150, lambda: match.step > 45)
    shot("rummy-against-pc")
    assert match.step > 45, match.step
    adb("shell", "input", "keyevent", "3")
    rest(4)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    step = match.step
    play_rummy(90, lambda: match.step > step + 8)
    shot("rummy-back-again")
    assert match.step > step + 8 and pc.scene.game.totals == match.game.totals, (match.step, step)
    print("rummy moves", match.step, match.game.totals)
    adb("shell", "input", "keyevent", "4")
    tap("End game for everyone")
    tap("Leave")

    print("hold 'em for pros against the PC", flush=True)
    wait(lambda seen: isinstance(pc.scene, A.Lobby), "the PC out of Rummy")
    if pc.line.room is not None:
        pc.line.leave()
    wait(lambda seen: pc.scene.where == "hall", "the PC back in the lobby")
    tap("New game")
    tap("Texas Hold ’Em")
    tap("Pro")
    shot("choosing-holdem")
    tap("Open game")
    wait(lambda seen: any(r["game"] == "holdem" for r in pc.line.rooms), "the phone's table")
    pc.line.join(next(r["room"] for r in pc.line.rooms if r["game"] == "holdem"))
    wait(lambda seen: "PC" in seen, "the PC at it")
    tap("Start game")
    wait(lambda seen: isinstance(pc.scene, HT.HoldemTable), "Hold 'Em on the PC")
    play_holdem(120, lambda: pc.scene.game.hand_no > 2)
    shot("holdem-against-pc")
    assert pc.scene.game.hand_no > 2, pc.scene.game.hand_no
    tap("Leave")
    if "Sure?" in screen()[1]:
        tap("Sure?")
    wait(lambda seen: "Pro series" in seen, "the standing after a pro table")
    shot("pro-series")
    tap("Back")
    wait(lambda seen: "Sit down" in seen or "Start game" in seen, "the setup")
    pc.scene.quit_game()
    pc.go_lobby()

    print("dominoes against the PC", flush=True)
    tap(next(t for t in screen()[1] if t.startswith(("Play online", "Chat: "))))
    wait(lambda seen: pc.line.room is None and pc.scene.where == "hall", "the PC in the lobby")
    tap("New game")
    tap("Dominoes")
    tap("Draw")
    shot("choosing-domino")
    tap("Open game")
    wait(lambda seen: any(r["game"] == "domino" for r in pc.line.rooms), "the phone's game of Dominoes")
    pc.line.join(next(r["room"] for r in pc.line.rooms if r["game"] == "domino"))
    wait(lambda seen: "PC" in seen, "the PC in it")
    tap("Start game")
    wait(lambda seen: isinstance(pc.scene, DT.DominoTable), "Dominoes on the PC")
    match = next(r for r in place.server.rooms.values() if r.game == "domino").match
    play_domino(100, lambda: match.step > 14)
    shot("domino-against-pc")
    assert match.step > 14, match.step
    print("domino moves", match.step, match.game.totals, flush=True)
    adb("shell", "input", "keyevent", "4")
    tap("End game for everyone")
    tap("Leave")
    tap("Back")
    pc.line.leave()
    pc.go_lobby()

    print("spades against the PC, with emojis", flush=True)
    emoji_for(place)
    tap(next(t for t in screen()[1] if t.startswith(("Play online", "Chat: "))))
    wait(lambda seen: pc.line.room is None and pc.scene.where == "hall", "the PC in the lobby")
    tap("New game")
    tap("Spades")
    shot("choosing-spades")
    tap("Open game")
    wait(lambda seen: any(r["game"] == "spades" for r in pc.line.rooms), "the phone's game of Spades")
    pc.line.join(next(r["room"] for r in pc.line.rooms if r["game"] == "spades"))
    wait(lambda seen: "PC" in seen, "the PC in it")
    tap("Start game")
    wait(lambda seen: isinstance(pc.scene, GT.SpadesTable), "Spades on the PC")
    match = next(r for r in place.server.rooms.values() if r.game == "spades").match
    play_spades(100, lambda: match.step > 20)
    shot("spades-against-pc")
    assert match.step > 20, match.step
    print("spades moves", match.step, match.game.totals, flush=True)
    adb("logcat", "-c")
    tap_emoji(1, "emoji-button")
    tap_emoji(2, "emoji-picker")
    wait(lambda seen: any("Zoe" in line and ":Four Colors:" in line for line in pc.scene.wire.chat), "the emoji on the PC")
    drawn("^E(\t[^\t]*){2}\t[2-9]\\d\\d", "it over the table")
    shot("emoji-large")
    rest(2)
    heard = adb("logcat", "-d", "-s", "TenThousand")
    assert "sound of " in heard and ", at once" in heard, "it was not heard at once"
    adb("shell", "input", "keyevent", "4")
    tap("End game for everyone")
    tap("Leave")
    tap("Back")
    pc.line.leave()
    pc.go_lobby()

    print("looking on", flush=True)
    wait(lambda seen: pc.line.room is None and pc.scene.where == "hall", "the PC in the lobby again")
    pc.settings.game = "rummy"
    pc.scene.new_game()
    wait(lambda seen: pc.line.room is not None, "the PC's room")
    pc.scene.add_computer()
    wait(lambda seen: len(pc.line.players) == 2, "its computer")
    pc.line.say(t="start")
    wait(lambda seen: isinstance(pc.scene, T.RummyTable), "the PC playing")
    tap(next(t for t in screen()[1] if t.startswith(("Play online", "Chat: "))))
    tap("Watch")
    wait(lambda seen: "Stop watching" in seen, "the phone looking on")
    rest(3)
    shot("watching")
    tap("Stop watching")

    print("winning a set", flush=True)
    wait(lambda seen: "New game" in seen, "the lobby again")
    place.loop.call_soon_threadsafe(lambda: place.server.win(place.server.find("zoe"), "holdem", "hard"))
    wait(lambda seen: "You won a new set!" in seen and "Put them on" in seen, "the new set")
    drawn("^I\t.*\tcards\tholdem-hard-cards", "the card in the show")
    shot("won-a-set")
    tap("Put them on")
    wait(lambda seen: place.server.find("zoe").look[2:] == ["holdem-hard-face", "holdem-hard-cards"], "it to be worn")
    tap("Back")
    tap("Rewards")
    wait(lambda seen: "Take off" in seen, "the page with the sets")
    shot("rewards")
    tap("Take off")
    wait(lambda seen: "Use all" in seen and place.server.find("zoe").look[2] == "", "it to be taken off")
    tap("Back")
    wait(lambda seen: "Pick a game" in seen, "the first screen")        # before it is won: the show comes up wherever we are
    emoji_of_today(place)
    wait(lambda seen: "One time only!" in seen and "Once more" in seen, "the emoji of today")
    drawn("^E\t", "it in the show")
    shot("one-time-only")
    tap("It's mine!")
    wait(lambda seen: place.server.gifts.told == {"zoe": ["three-colors"]}, "it to be known as shown")
    place.loop.call_soon_threadsafe(lambda: place.server.win(place.server.find("zoe"), "domino", "easy"))
    wait(lambda seen: "You won a new set!" in seen and "Put them on" in seen, "the set for Dominoes")
    drawn("^M\t.*\tdomino-easy-bone", "the back of a domino in the show")
    shot("won-dominoes")
    tap("Put them on")
    wait(lambda seen: place.server.find("zoe").bone == "domino-easy-bone", "it to be worn")
    tap("Dominoes")
    tap("Start game")
    drawn("^M\t.*\tdomino-easy-bone", "the backs of the dominoes")
    rest(6)
    shot("domino-backs")
    leave_dominoes()

    print("a picture of a game from the server", flush=True)
    folder = Path("pc-data/banners")
    folder.mkdir(parents=True, exist_ok=True)
    red = A.pygame.Surface((960, 540))
    red.fill((200, 30, 30))
    A.pygame.image.save(red, str(folder / "Rummy (Coming Soon).png"))
    place.loop.call_soon_threadsafe(lambda: setattr(place.server, "banners", S.Banners(folder)))
    place.loop.call_soon_threadsafe(lambda: place.server.banners.tell(place.server.find("zoe")))
    drawn("^N\t.*\tbanner-rummy", "the server's picture of Rummy")
    shot("banner")
    pc.close()
    PC.clear()
    update_itself(Path("newer/app-debug.apk").read_bytes())
    log = adb("logcat", "-d")
    assert "the game stopped" not in log and "FATAL EXCEPTION" not in log, log[-6000:]
    print("all fine")


if __name__ == "__main__":
    random.seed(1)
    main()
