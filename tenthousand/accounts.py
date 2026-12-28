"""Who may come in: names, passwords and the devices that are signed in.

Everything is in accounts.json beside the server. It holds no password, only a slow,
salted hash of each, and no sign-in token either, only its hash.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
import unicodedata
from collections import defaultdict, deque
from pathlib import Path

COST = 2 ** 15, 8, 3            # scrypt: about 32 MB and a fifth of a second per try
SHORTEST, LONGEST = 8, 100      # characters in a password
DEVICES = 10                    # signed in at once per person; the oldest goes first
MAX_ACCOUNTS = 1000
WINDOW = 600                    # seconds in which wrong tries are counted
PER_PLACE, PER_NAME = 10, 30    # that many wrong tries, from one address and for one name
log = logging.getLogger("tenthousand")


class Refused(Exception):
    """Why someone may not come in. again: their device has to forget that it was signed in."""
    def __init__(self, why, again=False):
        super().__init__(why)
        self.why, self.again = why, again


def read_user(value):
    """A name as people write it, or None if it cannot be one."""
    if not isinstance(value, str) or len(value) > 100:
        return None
    name = " ".join(unicodedata.normalize("NFKC", value).split())
    ok = 2 <= len(name) <= 12 and all(c.isalnum() or c in " _-." for c in name) and any(c.isalnum() for c in name)
    return name if ok else None


def key_of(name):
    """Capitals make no difference to who someone is."""
    return name.casefold()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def scramble(password, salt, n, r, p):
    text = unicodedata.normalize("NFKC", password).encode()
    return hashlib.scrypt(text, salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def seal(password):
    salt = secrets.token_bytes(16)
    return "$".join(["scrypt", *map(str, COST), salt.hex(), scramble(password, salt, *COST).hex()])


def fits(password, sealed):
    _, n, r, p, salt, made = sealed.split("$")
    return hmac.compare_digest(scramble(password, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(made))


def place_of(address):
    """Whoever has one IPv6 address usually has all that start the same."""
    return ":".join(address.split(":")[:4]) if address.count(":") > 1 else address


class Accounts:
    def __init__(self, code, path=None, clock=time.monotonic):
        self.code, self.path, self.clock = code, path and Path(path), clock
        self.people = {}                        # key -> {"name", "password", "devices"}
        self.wrong = defaultdict(deque)         # place or name -> times of wrong tries
        self.seen = None                        # which version of the file this is
        self.busy = asyncio.Semaphore(2)        # hashing is heavy on purpose
        self.blank = None
        self.look()

    # -- the file --
    def stamp(self):
        try:
            return self.path.stat().st_mtime_ns if self.path else None
        except FileNotFoundError:
            return None

    def look(self):
        """Read the file if someone else changed it. True if so."""
        stamp = self.stamp()
        if stamp is None or stamp == self.seen:
            return False
        people = json.loads(self.path.read_text("utf-8"))["people"]
        for key, who in people.items():
            if key != key_of(who["name"]) or len(who["password"].split("$")) != 6 or type(who["devices"]) is not list:
                raise ValueError(f"accounts.json is damaged at {key!r}")
        self.people, self.seen = people, stamp
        return True

    def save(self):
        if not self.path:
            return
        new = self.path.with_name(self.path.name + ".new")
        new.write_text(json.dumps({"people": self.people}, indent=1, ensure_ascii=False), "utf-8")
        for left in range(9, -1, -1):           # a virus scanner may have it open for a moment
            try:
                os.replace(new, self.path)
                break
            except PermissionError:
                if not left:
                    raise
                time.sleep(.02)
        self.seen = self.stamp()

    # -- slowing down guesses --
    def count(self, *keys):
        """Count a try as wrong until it turns out right. Refuses if there were too many."""
        now = self.clock()
        if len(self.wrong) > 10_000:
            for key in [k for k, times in self.wrong.items() if not times or now - times[-1] > WINDOW]:
                del self.wrong[key]
        for key, most in zip(keys, (PER_PLACE, PER_NAME)):
            times = self.wrong[key]
            while times and now - times[0] > WINDOW:
                times.popleft()
            if len(times) >= most:
                raise Refused("Too many wrong tries. Try again in ten minutes.")
        for key in keys:
            self.wrong[key].append(now)

    def right(self, *keys):
        for key in keys:
            if self.wrong[key]:
                self.wrong[key].pop()

    async def work(self, job, *args):
        async with self.busy:
            return await asyncio.to_thread(job, *args)

    async def check(self, key, password):
        """Whether that is this person's password. Takes as long for a name that does not exist."""
        self.blank = self.blank or await self.work(seal, "nobody")
        sealed = self.people[key]["password"] if key in self.people else self.blank
        ok = await self.work(fits, password, sealed)
        return ok and key in self.people and self.people[key]["password"] == sealed     # still

    # -- coming in --
    def signed_in(self, key, device):
        return key in self.people and device in self.people[key]["devices"]

    async def admit(self, msg, address):
        """(key, device, new token or None) for someone who may come in, or Refused."""
        name, token, password = read_user(msg.get("user")), msg.get("token"), msg.get("password")
        key = key_of(name) if name else ""
        if token:
            if not self.signed_in(key, digest(str(token))):
                raise Refused("Please sign in again.", again=True)
            return key, digest(str(token)), None
        if not isinstance(password, str) or len(password) > LONGEST:
            raise Refused("That name and password do not go together.")
        tries = "at " + place_of(address), "as " + key
        self.count(*tries)
        new = "code" in msg
        if new:
            self.welcome_code(msg["code"])
            if not name:
                raise Refused("A name has 2 to 12 letters or numbers.")
            if key.startswith("computer"):
                raise Refused("That name is taken. Choose another one.")
        if new and key not in self.people:
            self.right(*tries)
            await self.create(name, password)
        elif await self.check(key, password):   # also when "create" is sent twice on a bad line
            self.right(*tries)
        else:
            raise Refused("That name is taken. Choose another one." if new
                          else "That name and password do not go together.")
        token = secrets.token_urlsafe(32)
        self.people[key]["devices"] = [*self.people[key]["devices"], digest(token)][-DEVICES:]
        self.keep()
        return key, digest(token), token

    def welcome_code(self, code):
        given = " ".join(str(code)[:100].lower().split()).replace(" ", "-").encode("utf-8", "replace")
        if not hmac.compare_digest(given, self.code.lower().encode()):
            raise Refused("That family code is not right.")

    def keep(self):
        try:
            self.save()
        except OSError:
            log.exception("could not write accounts.json")
            raise Refused("The server could not save that. Tell whoever runs it.") from None

    @staticmethod
    def good(password, name):
        if len(password) < SHORTEST:
            raise Refused(f"A password needs at least {SHORTEST} characters.")
        if len(password) > LONGEST:
            raise Refused(f"A password can have {LONGEST} characters at most.")
        if key_of(password.strip()) == key_of(name):
            raise Refused("Choose a password that is not your name.")

    async def create(self, name, password):
        self.good(password, name)
        if len(self.people) >= MAX_ACCOUNTS:
            raise Refused("There are too many accounts on this server.")
        sealed = await self.work(seal, password)
        if key_of(name) in self.people:         # someone was quicker
            raise Refused("That name is taken. Choose another one.")
        self.people[key_of(name)] = {"name": name, "password": sealed, "devices": []}
        log.info("%s made an account", name)

    # -- later on --
    async def change(self, key, device, old, new, address):
        """A new password. Every other device has to sign in again."""
        if not isinstance(old, str) or not isinstance(new, str):
            raise Refused("Type both passwords.")
        tries = "at " + place_of(address), "as " + key
        self.count(*tries)
        if not await self.check(key, old[:LONGEST + 1]):
            raise Refused("Your current password is not right.")
        self.right(*tries)
        self.good(new, self.people[key]["name"])
        sealed = await self.work(seal, new)
        if key not in self.people:
            raise Refused("Please sign in again.")
        self.people[key].update(password=sealed, devices=[device])
        self.keep()

    def sign_out(self, key, device):
        if self.signed_in(key, device):
            self.people[key]["devices"].remove(device)
            self.keep()

    # -- for whoever runs the server --
    def reset(self, name):
        """A new password to pass on to someone who forgot theirs."""
        password = "-".join(f"{secrets.randbelow(10_000):04}" for _ in range(3))
        self.people[key_of(name)].update(password=seal(password), devices=[])
        self.save()
        return password

    def remove(self, name):
        del self.people[key_of(name)]
        self.save()
