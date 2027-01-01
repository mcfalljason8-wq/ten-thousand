"""Animated emojis with sound. Each is a folder in "emojis" beside the server, and its name is that of the folder:
    King of Spades - Laughing/king_laugh_sheet.png      all of its pictures in one, from left to right and top to bottom
                              king_laugh.ogg            its sound, if it has one
                              README.txt                may say "Frame size: 256 x 256", "Frames: 12" and "Frame duration: 200 ms"
In the chat an emoji is a line with nothing but :its name:, and that is what older versions show.
The server hands them out in parts; a device keeps them. No drawing in here."""
import base64
import contextlib
import hashlib
import json
import logging
import re
import time
from collections import namedtuple

from .net import read_text, size_of

log = logging.getLogger("tenthousand")
PART = 200_000                  # bytes sent at once
SHEET, SOUND = 3_000_000, 1_000_000     # at most
LONGEST = 10_000                # ms
MOST = 200                      # emojis
KINDS = "sheet", "sound"

# size: of one picture, wide and high; ms: how long each is seen; sheet, sound: how many bytes those have
About = namedtuple("About", "name digest size frames ms sheet sound")


def code(name):
    """What is said in the chat."""
    return f":{name}:"


def digest_of(sheet, sound):
    return hashlib.sha256(sheet + sound).hexdigest()[:16]


def read_about(data):
    """One that was sent to us, or a ValueError."""
    name, digest, *numbers = data
    size, frames, ms, sheet, sound = (int(n) for n in numbers)
    about = About(read_text(name, 40).replace(":", ""), str(digest), size, frames, ms, sheet, sound)
    if (not about.name or not re.fullmatch("[0-9a-f]{16}", about.digest) or not 16 <= size <= 1024 or not 1 <= frames <= 400
            or not 20 <= ms <= 2000 or frames * ms > LONGEST or not 0 < sheet <= SHEET or not 0 <= sound <= SOUND):
        raise ValueError("bad emoji")
    return about


def read_all(data):
    """{key: About} of those that make sense."""
    found = {}
    for key, about in list(data.items())[:MOST]:
        with contextlib.suppress(ValueError, TypeError):
            if re.fullmatch("[a-z0-9-]{1,40}", key):
                found[key] = read_about(about)
    return found


def read_folder(folder):
    """(key, About, sheet, sound) of the emoji in this folder, or a ValueError that says what is wrong."""
    files = sorted(p for p in folder.iterdir() if p.is_file())
    sheets = [p for p in files if p.suffix.lower() in (".png", ".webp")]
    sheets = [p for p in sheets if "sheet" in p.stem.lower()] or sheets
    sounds = [p for p in files if p.suffix.lower() == ".ogg"] or [p for p in files if p.suffix.lower() == ".wav"]
    if not sheets:
        raise ValueError("there is no PNG or WebP with its pictures in it")
    sheet, sound = sheets[0].read_bytes(), sounds[0].read_bytes() if sounds else b""
    notes = " ".join(p.read_text("utf-8-sig", "replace") for p in files if p.suffix.lower() == ".txt")

    def said(what, default):
        found = re.search(what + r"\D{0,3}(\d+)", notes, re.IGNORECASE)
        return int(found[1]) if found else default
    w, h = size_of(sheet) or (0, 0)
    size = said("frame size:", 256)
    if not w or max(w, h) > 8192 or w % size or h % size:
        raise ValueError(f"{sheets[0].name} is {w} x {h}, which is not made of squares of {size}")
    frames = said(r"\bframes:", w // size * (h // size))
    name = re.sub(r"\s+", " ", folder.name.replace(":", "")).strip()[:40].strip()
    key = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-")
    if not key or frames > w // size * (h // size):
        raise ValueError(f"its name needs letters, and there is no room for {frames} pictures")
    about = About(name, digest_of(sheet, sound), size, frames, said("frame duration:", 100), len(sheet), len(sound))
    try:
        return key, read_about(about), sheet, sound
    except ValueError:
        raise ValueError(f"it may last {LONGEST // 1000} seconds, with {SHEET // 10 ** 6} MB of pictures and {SOUND // 10 ** 6} MB of sound") from None


class Folder:
    """All emojis in a folder, looked at again when something changes."""
    def __init__(self, folder=None):
        self.folder, self.seen, self.all, self.data = folder, None, {}, {}      # data: key -> {"sheet": bytes, "sound": bytes}
        self.look()

    def look(self):
        """True if there is something new."""
        try:
            folders = sorted(p for p in self.folder.iterdir() if p.is_dir())
            stamp = [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for folder in folders for p in sorted(folder.iterdir()) if p.is_file()]
        except (OSError, AttributeError):       # there is no such folder, or a file has just gone
            folders, stamp = [], []
        if stamp == self.seen:
            return False
        self.seen, found, data = stamp, {}, {}
        for folder in folders[:MOST]:
            try:
                key, about, sheet, sound = read_folder(folder)
            except (OSError, ValueError) as e:
                log.error("the emoji %s is not usable: %s", folder.name, e)
                if isinstance(e, OSError):      # still being copied
                    self.seen = None
                continue
            found[key], data[key] = about, {"sheet": sheet, "sound": sound}
        if found == self.all:
            return False
        self.all, self.data = found, data
        log.info("emojis: %s", ", ".join(about.name for about in found.values()) or "none")
        return True

    def tell(self, person):
        if "emojis" in person.can:
            person.send(t="emojis", all=self.all)

    def hand(self, person, msg):
        """A part of one that somebody asked for."""
        key, kind, at = msg.get("id"), msg.get("kind"), msg.get("at")
        if key in list(self.data) and kind in KINDS and type(at) is int and 0 <= at < len(self.data[key][kind]):
            person.send(t="emoji", id=key, kind=kind, at=at, digest=self.all[key].digest,
                        data=base64.b64encode(self.data[key][kind][at:at + PART]).decode())


class Emojis:
    """Those this device has. kept: where it keeps what a server sent; own: a Folder of its own, for trying things out."""
    WAIT = 20                                   # seconds until we ask again

    def __init__(self, kept, own=None):
        self.kept, self.own = kept, own or Folder()
        self.sent, self.coming = {}, None       # from the server; and [line, key, kind, bytes so far, when we asked]
        self.ready = None                       # what "all" found, until something changes
        self.failed = set()                     # digests that did not arrive as they should
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):
            self.sent = read_all(json.loads((kept / "emojis.json").read_text("utf-8")))

    def path(self, key, kind):
        return self.kept / f"{key}-{self.sent[key].digest}.{kind}"

    def here(self, key):
        return key in self.sent and all(self.path(key, kind).exists() for kind in KINDS)

    @property
    def all(self):
        """{key: About} of those we could show now."""
        if self.ready is None:
            self.ready = {**self.own.all, **{key: about for key, about in self.sent.items() if self.here(key)}}
        return self.ready

    def find(self, text):
        """The key of the emoji a line in the chat stands for, or None."""
        if len(text) < 3 or text[0] != ":" or text[-1] != ":":
            return None
        return next((key for key, about in self.all.items() if code(about.name) == text), None)

    def read(self, key):
        """(pictures, sound) as bytes."""
        if self.here(key):
            return tuple(self.path(key, kind).read_bytes() for kind in KINDS)
        return tuple(self.own.data[key][kind] for kind in KINDS)

    def keep_up(self, line):
        """Every frame while signed in: ask for what we do not have yet, one part after the other."""
        if line.emojis is not None:
            self.sent, line.emojis, self.ready = line.emojis, None, None
            self.keep("emojis.json", json.dumps(self.sent).encode())
        while line.parts:
            self.take(line, line.parts.popleft())
        if self.coming and (self.coming[0] is not line or time.monotonic() - self.coming[4] > self.WAIT):
            self.coming = None
        if not self.coming and "emojis" in line.can:
            key = next((key for key, about in self.sent.items() if about.digest not in self.failed and not self.here(key)), None)
            if key:
                self.coming = [line, key, "sheet", {"sheet": b"", "sound": b""}, 0]
                self.ask()

    def ask(self):
        line, key, kind, got, _ = self.coming
        self.coming[4] = time.monotonic()
        line.say(t="emoji", id=key, kind=kind, at=len(got[kind]))

    def take(self, line, msg):
        if not self.coming or self.coming[0] is not line or msg.get("id") != self.coming[1] or msg.get("kind") != self.coming[2]:
            return
        _, key, kind, got, _ = self.coming
        about = self.sent.get(key)
        if not about or msg.get("digest") != about.digest or msg.get("at") != len(got[kind]):
            self.coming = None                  # it was changed meanwhile
            return
        try:
            got[kind] += base64.b64decode(msg["data"])
        except (KeyError, ValueError, TypeError):
            got[kind] += b"?" * SHEET
        if len(got[kind]) < getattr(about, kind):
            self.ask()
        elif kind == "sheet" and about.sound:
            self.coming[2] = "sound"
            self.ask()
        else:
            self.coming = self.ready = None
            if digest_of(got["sheet"], got["sound"]) != about.digest or not all(
                    [self.keep(self.path(key, kind).name, got[kind]) for kind in KINDS]):
                self.failed.add(about.digest)

    def keep(self, name, data):
        try:
            self.kept.mkdir(parents=True, exist_ok=True)
            (self.kept / name).write_bytes(data)
            return True
        except OSError:
            return False
