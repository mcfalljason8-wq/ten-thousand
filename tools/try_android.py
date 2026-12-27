"""Plays the installed debug app on an emulator or phone over adb, alone and against
the PC version, saving screenshots.    python tools/try_android.py <folder>"""
import os
import random
import subprocess
import sys
import time
from pathlib import Path

os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", APPDATA=str(Path("pc-data").resolve()))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tenthousand import app as A  # noqa: E402
from tenthousand import net  # noqa: E402
from tenthousand.lobby import Lobby  # noqa: E402
from tests.test_net import act, state, tick  # noqa: E402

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
        time.sleep(.01)


def screen():
    text = adb("exec-out", "run-as", APP, "cat", "files/frame.txt")
    labels = {}
    for line in text.split("\n")[1:]:
        kind, *a = line.split("\t")
        if kind == "T" and len(a) == 7:
            labels[a[6]] = float(a[0]), float(a[1]), a[4][:2] == "ff"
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
    print(sorted(labels), adb("logcat", "-d", "-t", "200", "*:W"))
    raise SystemExit(f"never saw {what}")


def tap(label, seconds=40):
    _, labels = wait(lambda seen: label in seen and seen[label][2], label, seconds)
    adb("shell", "input", "tap", *(str(round(v)) for v in labels[label][:2]))
    rest(.5)


def type_in(text):
    rest(1.5)
    adb("shell", "input", "keycombination", "113", "29")        # select all
    adb("shell", "input", "text", text)
    rest(.5)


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
        elif "Roll for first" in live:
            tap("Roll for first", 3)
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


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    adb("shell", "settings", "put", "secure", "immersive_mode_confirmations", "confirmed")
    adb("logcat", "-c")
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    adb("shell", "run-as", APP, "sh", "-c", "'mkdir -p files; touch files/watch'")
    wait(lambda seen: "Start game" in seen, "the first screen", 90)
    shot("setup")
    tap("Player 1")
    type_in("Zoe")
    shot("typing")
    adb("shell", "input", "keyevent", "66")
    wait(lambda seen: "Zoe" in seen, "the new name")
    tap("House rules")
    shot("rules")
    tap("Players")
    tap("Start game")
    tap("Roll for first")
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
    play(15)
    shot("free")
    adb("shell", "input", "keyevent", "4")
    tap("End game, change setup")

    print("PC hosts, phone joins", flush=True)
    A.dice3d.render = lambda r, side, **k: A.pygame.Surface((4, 4))
    pc = A.App((320, 200))
    PC.append(pc)
    wire = net.Host([A.seat("PC")], pc.settings.rules, "", 0)
    pc.go_lobby(wire)
    tap("Network play")
    tap("Join by address")
    type_in(f"10.0.2.2:{wire.port}")
    adb("shell", "input", "keyevent", "66")
    wait(lambda seen: "Waiting for the host to start…" in seen, "the host's room")
    shot("joined")
    wire.start()
    pc.go_table(wire)
    turns = lambda: all(len(p.history) >= 2 for p in pc.scene.game.players)      # noqa: E731
    play(120, turns)
    shot("against-pc")
    assert turns(), state(pc.scene)
    print(state(pc.scene))
    pc.go_setup()
    wire.close()
    wait(lambda seen: "Join by address" in seen, "the end of the game")

    print("phone hosts, PC joins", flush=True)
    tap("Host a game")
    shot("hosting")
    adb("forward", "tcp:47899", f"tcp:{net.PORT}")
    pc.scene = Lobby(pc)
    pc.settings.players[0][0] = "PC"
    pc.scene.join("127.0.0.1:47899")
    wait(lambda seen: "PC" in seen, "the PC in the phone's room")
    shot("pc-joined")
    tap("Start game")
    wait(lambda seen: isinstance(pc.scene, A.Table), "the game on the PC")
    play(150, turns)
    shot("phone-hosting")
    assert turns(), state(pc.scene)
    print(state(pc.scene))
    log = adb("logcat", "-d")
    assert "the game stopped" not in log and "FATAL EXCEPTION" not in log, log[-6000:]
    print("all fine")


if __name__ == "__main__":
    random.seed(1)
    main()
