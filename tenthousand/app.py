"""The window: the setup screen of 10,000, its table, score pad."""
import contextlib
import ctypes
import json
import math
import os
import random
import sys
import time
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

import pygame

from . import VERSION, ai, dice3d, net, update
from .game import BUST, CHOOSE, OVER, Game, Player
from .home import TRIAL, Home
from .lobby import Lobby
from .net import MAX_PLAYERS, read_color, read_rules
from .records import KINDS, LEVELS as RANKS, PAGES, Records, beats, shown
from .rules import WINNING_SCORE, Rules, best, kind_value
from .rummy_ai import LEVELS
from .holdem import CHIPS, RISES
from .holdem_match import BUYS, STAKES
from .colors import SWATCHES, Picker, contrast  # noqa: F401
from .domino import KINDS as DOMINOES
from .emojis import Emojis, Folder
from .gifts import DEEDS
from .emotes import Emotes
from .domino_table import CLASSIC, DominoSetup, DominoTable
from .spades_table import SpadesSetup, SpadesTable
from .holdem_table import HoldemSetup, HoldemTable, fit_stakes
from .rummy_table import RummySetup, RummyTable
from .rewards import Rewards
from .show import Entry, Gift, Podium, Prize, Versus, ranked
from .skins import Skins
from .ui import (ASSETS, BRASS, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, PAPER_LINE, RED, SOFT,
                 SOFT, UI, H, Playing, W)

TRAY = (30, 30, 830, 620)
FELT = (52, 52, 786, 576)
RAIL = (140, 68, 610, 78)
PAD = (890, 30, 360, 672)
DIE, KEPT = 82, 52
START = (940, 890)                      # off the bottom edge: the player's right hand
ROLL_KEYS = (pygame.K_SPACE, pygame.K_r)
ENTER_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)
BANK_KEYS = (pygame.K_b,) + ENTER_KEYS


def settings_path():
    return Path(os.environ.get("APPDATA", Path.home())) / "TenThousand" / "settings.json"


BUSTS = {"points": "points lost", "word": "shown", "hide": "hidden"}     # on the score pad


def seat(name, cpu=False, body=dice3d.IVORY, pips=dice3d.PIP):
    """One line of the player list."""
    return [name, cpu, body, pips]


class Settings:
    def __init__(self):
        self.players = [seat("Player 1"), seat("Computer", True)]
        self.rules = Rules()
        self.sound = True
        self.busts = "points"
        self.server = self.code = self.user = ""        # for playing online
        self.rummy = {"target": 500, "computers": 2, "level": "easy", "sudden": False}
        self.holdem = {"chips": 1000, "rise": 10, "ante": False, "computers": 3, "level": "easy",
                       "tier": "casual", "buy": 500, "small": 5, "big": 10, "stake": 0, "limit": False}
        self.domino = {"kind": "fives", "target": 100, "computers": 1, "level": "easy", "partners": False, "muggins": False}
        self.spades = {"target": 500, "level": "easy", "jokers": False}
        self.tiles = ["Dominoes", False, *CLASSIC]      # the colors of our set: tiles, pips and backs
        self.game = "dice"              # what we last played online
        self.skins = {}                 # pictures: {skin: (name, digest)}
        self.large = {}                 # those we also have large: {skin: digest}
        self.wear, self.hold = [], []   # those we may use on our dice, and on the back of our cards
        self.skin = self.back = ""      # and the ones we do use
        self.show = []                  # our avatars: pictures for next to our name, and for nothing else
        self.face = ""                  # and the one we use, or "" for a plain die in our colors
        self.tops, self.top = [], ""    # those for the back of our dominoes, and the one we use
        self.banners = {}               # what the server has for the first screen: {game: [digest, whether it is still to come]}
        self.sets, self.won = [], []    # the sets there are pictures for, and those we have won
        self.owed = []                  # [account, set]: won, but the server does not know yet
        self.deeds = []                 # [account, what it did]: the same for what earns an emoji
        self.token = ""                 # keeps this device signed in; the password is not kept
        try:
            data = json.loads(settings_path().read_text("utf-8"))
            rules = read_rules(data["rules"])
            players = [seat(str(p[0])[:12], bool(p[1]),
                            read_color(p[2] if len(p) > 2 else None, dice3d.IVORY),
                            read_color(p[3] if len(p) > 3 else None, dice3d.PIP))
                       for p in data["players"]][:MAX_PLAYERS]
            if len(players) >= 2:
                self.players = players
            self.rules = rules
            self.sound = bool(data["sound"])
            if data.get("busts") in list(BUSTS):
                self.busts = data["busts"]
            for name, low, high in (("target", 50, 100_000), ("computers", 1, 5)):
                self.rummy[name] = max(low, min(high, int(data.get("rummy", {}).get(name, self.rummy[name]))))
            if data.get("rummy", {}).get("level") in list(LEVELS):
                self.rummy["level"] = data["rummy"]["level"]
            self.rummy["sudden"] = data.get("rummy", {}).get("sudden") is True
            poker = data.get("holdem", {})
            for name, choices in (("chips", CHIPS), ("rise", RISES), ("computers", range(1, 6)), ("level", list(LEVELS)), ("ante", (False, True)),
                                  ("tier", ("casual", "pro")), ("buy", BUYS), ("small", STAKES[1:]), ("big", STAKES[2:]),
                                  ("stake", STAKES), ("limit", (False, True))):
                if poker.get(name) in choices:
                    self.holdem[name] = type(self.holdem[name])(poker[name])
            bones = data.get("domino", {})
            for name, choices in (("kind", DOMINOES), ("target", range(10, 10_001)), ("computers", range(1, 5)), ("level", list(LEVELS)),
                                  ("partners", (False, True)), ("muggins", (False, True))):
                if bones.get(name) in choices:
                    self.domino[name] = type(self.domino[name])(bones[name])
            tricks = data.get("spades", {})
            for name, choices in (("target", range(50, 10_001)), ("level", list(LEVELS)), ("jokers", (False, True))):
                if tricks.get(name) in choices:
                    self.spades[name] = type(self.spades[name])(tricks[name])
            self.tiles[2:] = (read_color(color, old) for color, old in zip([*data.get("tiles", []), None, None, None], CLASSIC))
            online = data.get("online", {})
            fit_stakes(self.holdem)
            self.game = online["game"] if online.get("game") in list(net.GAMES) else "dice"
            self.server, self.code, self.user, self.token = (
                str(online.get(name, ""))[:100] for name in ("server", "code", "user", "token"))
            pictures = data.get("skins", {})
            self.skins = {net.read_skin(s): (str(name), str(digest)) for s, (name, digest) in pictures.get("all", {}).items()}
            self.large = {s: str(digest) for s, digest in pictures.get("large", {}).items() if s in self.skins}
            self.wear = [s for s in pictures.get("wear", []) if s in self.skins]
            self.hold = [s for s in pictures.get("hold", []) if s in self.skins]
            self.show = [s for s in pictures.get("show", []) if s in self.skins]
            self.skin = pictures["on"] if pictures.get("on") in self.wear else ""
            self.back = pictures["back"] if pictures.get("back") in self.hold else ""
            self.face = pictures["face"] if pictures.get("face") in self.show else ""
            self.tops = [s for s in pictures.get("tops", []) if s in self.skins]
            self.top = pictures["top"] if pictures.get("top") in self.tops else ""
            self.sets, self.won = ([s for s in net.SETS if s in pictures.get(name, [])] for name in ("sets", "won"))
            self.owed = [[str(name), s] for name, s in pictures.get("owed", []) if s in net.SETS]
            self.deeds = [[str(name), deed] for name, deed in pictures.get("deeds", []) if deed in DEEDS]
            self.banners = {game: [str(digest), soon is True] for game, (digest, soon) in data.get("banners", {}).items() if game in net.BANNERS}
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            pass                        # first run or a damaged file: use the defaults

    def save(self):
        try:
            settings_path().parent.mkdir(parents=True, exist_ok=True)
            settings_path().write_text(json.dumps(
                {"players": self.players, "rules": asdict(self.rules), "sound": self.sound,
                 "busts": self.busts, "rummy": self.rummy, "holdem": self.holdem, "domino": self.domino, "spades": self.spades, "tiles": self.tiles[2:],
                 "skins": {"all": self.skins, "large": self.large, "wear": self.wear, "on": self.skin,
                           "hold": self.hold, "back": self.back, "show": self.show, "face": self.face, "tops": self.tops, "top": self.top,
                           "sets": self.sets, "won": self.won, "owed": self.owed, "deeds": self.deeds},
                 "banners": self.banners,
                 "online": {"server": self.server, "code": self.code, "user": self.user, "token": self.token, "game": self.game}},
                indent=1), "utf-8")
        except OSError:
            pass

    @property
    def me(self):
        """The first person in the player list."""
        return next((p for p in self.players if not p[1]), self.players[0])

    @property
    def wearing(self):
        """The picture on each player's dice."""
        return [self.skin if p is self.me else "" for p in self.players]

    def next_skin(self):
        """Another picture for our own dice, or none."""
        choices = ["", *self.wear]
        self.skin = choices[(choices.index(self.skin) + 1) % len(choices)]

    @property
    def skin_name(self):
        return self.skins[self.skin][0] if self.skin else "none"

    def next_back(self):
        """Another picture for the back of our cards, or none."""
        choices = ["", *self.hold]
        self.back = choices[(choices.index(self.back) + 1) % len(choices)]

    @property
    def back_name(self):
        return self.skins[self.back][0] if self.back else "classic"

    def next_face(self):
        """Another avatar next to our name, or none."""
        choices = ["", *self.show]
        self.face = choices[(choices.index(self.face) + 1) % len(choices)]

    @property
    def face_name(self):
        return self.skins[self.face][0] if self.face else "none"

    def next_top(self):
        """Another picture for the back of our dominoes, or none."""
        choices = ["", *self.tops]
        self.top = choices[(choices.index(self.top) + 1) % len(choices)]

    @property
    def top_name(self):
        return self.skins[self.top][0] if self.top else "plain"

    def pieces(self, s):
        """[(what for, picture)] of a set, as far as they have been made."""
        return [(use, f"{s}-{use}") for use in net.PARTS if f"{s}-{use}" in self.skins]

    WORN = {"cards": "back", "dice": "skin", "face": "face", "bone": "top"}        # what for -> where we keep which one we use

    def wears(self, use, skin):
        return getattr(self, self.WORN[use]) == skin

    def put_on(self, use, skin):
        setattr(self, self.WORN[use], skin)

    @property
    def look(self):
        """What others see of us: the colors of our dice, the picture on them, on our cards, next to our name and on our dominoes."""
        return *self.me[2:], self.skin, self.back, self.face, self.top

    def set_rule(self, **change):
        self.rules = Rules(**{**asdict(self.rules), **change})


class Sounds:
    def __init__(self, settings):
        self.settings = settings
        self.bank = {}
        try:
            pygame.mixer.init(44100, -16, 2, 512)
            pygame.mixer.set_num_channels(24)
            self.bank = {p.stem: pygame.mixer.Sound(str(p)) for p in ASSETS.glob("*.wav")}
        except pygame.error:
            pass                        # no sound device; play silently

    def play(self, name, volume=1.0):
        if self.settings.sound and name in self.bank:
            channel = self.bank[name].play()
            if channel:
                channel.set_volume(volume)

    def clack(self, force):
        self.play(f"clack{random.randrange(6)}", (.2 + .8 * force) * random.uniform(.75, 1))


def scoring_lines(rules):
    lines = [("Each 1", "100"), ("Each 5", "50"),
             ("Three 1s", f"{kind_value(1, 3):,}"),
             ("Three of any other kind", "face × 100"),
             ("Four, five, six of a kind", "doubles each time"),
             ("Straight 1–6", "1,500")]
    if rules.on("small_straight"):
        lines.append(("Small straight, five in a row", "500"))
    if rules.on("chase_straight"):
        lines.append(("One die off a straight", "re-roll it, miss = bust"))
    if rules.on("full_house"):
        lines.append(("Full house", "500, or the three if higher"))
    if rules.on("three_pairs"):
        lines.append(("Three pairs", "1,000"))
    if rules.on("four_plus_pair"):
        lines.append(("Four of a kind + pair", "four + 500"))
    if rules.on("two_triples"):
        lines.append(("Two three of a kinds", "both + 1,500"))
    if rules.opening_min:
        lines.append(("First score to get on the board", f"{rules.opening_min:,}"))
    return lines


class Die:
    """What one die looks like right now. The engine decides what it rolled."""
    def __init__(self, size=DIE, start=START):
        self.size, self.start = size, start
        self.shown = False
        self.paint = dice3d.IVORY, dice3d.PIP, ""       # body, pips, picture
        self.reset()

    def reset(self):
        self.throw = None
        self.pos, self.side, self.z = self.start, self.size, self.size / 2
        self.r = dice3d.IDENT
        self.glide = None
        self.kept = self.dim = False
        self.lift = 0.0
        self._cache = None

    def toss(self, face, target, delay, start=None):
        self.reset()
        self.shown = True
        start = start or (self.start[0] + random.uniform(-60, 60), self.start[1] + random.uniform(-40, 40))
        self.throw = dice3d.Throw(face, start, target, self.size, delay)
        self.pos = start

    def glide_to(self, target, side=None, time=.35):
        self.glide = (self.pos, target, self.side, side or self.side, 0.0, time)

    def update(self, dt, selected, sounds):
        if self.throw:
            hit = self.throw.update(dt)
            if hit:
                sounds.clack(hit)
            self.pos, self.z, self.r = self.throw.pos, self.throw.z, self.throw.r
            if self.throw.done:
                self.throw = None
        if self.glide:
            a, b, s0, s1, t, total = self.glide
            t = min(total, t + dt)
            k = t / total
            k = k * k * (3 - 2 * k)
            self.pos = a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
            self.side = s0 + (s1 - s0) * k
            self.z = self.side / 2 + 30 * math.sin(math.pi * k)
            self.glide = (a, b, s0, s1, t, total) if t < total else None
        self.lift += ((1 if selected else 0) - self.lift) * min(1, dt * 16)

    def draw(self, ui, selected):
        side = ui.px(self.side)
        up = dice3d.screen_lift(self.z, self.side) + self.lift * 12
        height = max(0, self.z / self.side - .5) + self.lift * .25
        blob = dice3d.shadow(side // 4 * 4, min(5, int(height * 3.5)))
        x, y = self.pos
        ui.screen.blit(blob, blob.get_rect(center=ui.pt(x + 7 + height * 22, y + 17 + height * 14)))
        if selected:
            half = self.side * .84
            ui.box((x - half, y - half - 5, half * 2, half * 2), (32, 96, 90), 22, BRASS, 3)
        body, pips, skin = self.paint
        skin = ui.skins.get(skin)
        key = side, self.dim, self.r, body, pips, skin
        if self._cache is None or self._cache[0] != key:
            img = dice3d.render(self.r, side, body=body, pips=pips, skin=skin)
            if self.dim:
                img.fill((150, 158, 160, 255), special_flags=pygame.BLEND_RGBA_MULT)
            self._cache = key, img
        img = self._cache[1]
        ui.screen.blit(img, img.get_rect(center=ui.pt(x, y - up)))


class Hand:
    """Dice being shaken, by a mouse or finger or with the whole phone."""
    ENOUGH = 350                        # how far they have to be shaken to be thrown

    def __init__(self, which, dice, throw, pos, phone=False):
        self.which, self.dice, self.throw, self.pos, self.phone = which, dice, throw, pos, phone
        self.moved = self.still = 0.0
        self.force, self.rattle = .15, 0.0
        self.thrown = False             # let go of; online they are kept until the server says how they fall

    def update(self, dt, pos, sounds):
        if dt <= 0:
            return
        way = math.dist(pos, self.pos)
        self.pos, self.moved, self.still = pos, self.moved + way, self.still + dt
        self.force += (min(1, way / dt / 1500) - self.force) * min(1, dt * 12)
        self.rattle -= dt * self.force
        if self.rattle < 0 and self.force > .2:
            sounds.clack(.4 * self.force)
            self.rattle = random.uniform(.03, .07)
        across = 3 if len(self.dice) > 4 else 2 if len(self.dice) > 1 else 1
        rows = -(-len(self.dice) // across)
        for i, die in enumerate(self.dice):
            gap, jitter = die.size * .8, die.size * .22 * self.force
            die.pos = (pos[0] + gap * (i % across - (across - 1) / 2) + random.uniform(-jitter, jitter),
                       pos[1] + gap * (i // across - (rows - 1) / 2) + random.uniform(-jitter, jitter))
            die.z = die.size * (1.3 + random.uniform(0, .5) * self.force)
            axis = random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1)
            die.r = dice3d.mul(dice3d.rot(axis, 16 * self.force * dt), die.r)


class Table(Playing):
    """A game in progress."""
    hand = None                         # dice being shaken
    def __init__(self, app, wire=None):
        self.app, self.ui, self.sounds = app, app.ui, app.sounds
        self.wire = wire                # the line to the server when playing online
        self.step = 0                   # moves made so far
        self.asked = False              # waiting for the server to confirm our move
        self.preview = None             # dice another player has picked so far
        setup = wire or app.settings
        players = [Player(p[0].strip() or f"Player {i + 1}", p[1]) for i, p in enumerate(setup.players)]
        self.paints = [(p[2], p[3], skin) for p, skin in zip(setup.players, setup.wearing)]
        self.mine = next((i for i, p in enumerate(app.settings.players) if p is app.settings.me), None)     # when we play here
        self.needed = None              # face wanted while chasing a straight
        self.bots = any(p.cpu for p in players)     # someone to beat who is not a person
        self.before = {k: app.records.value(k) for k in KINDS}
        self.broken = set()             # records set during this game
        self.toast = None
        self.game = Game(players, setup.rules, net.Feed() if wire else None)
        self.dice = [self.new_die() for _ in range(6)]
        self.selected = set()
        self.kept = 0                   # slots used on the rail
        self.seat = None                # whose turn is on show (None during the roll-off)
        self.contenders = list(range(len(players)))
        self.off_rolls = {}
        self.thrown = {}                # who threw their die in this round of the roll-off -> what it shows
        self.jolts, self.age = [], 0.0  # when the phone was shaken, on the clock of this table
        self.timer = 0.0
        self.banner = None
        self.plan = None                # what a computer player has decided
        self.after = None               # what to do when the timer runs out
        self.podium = None              # shown at the end
        self.mode = "off_wait"
        self.hold = 0.0                 # to let everyone see which dice a player takes
        self.behind = False             # asked the server for all that we missed
        pygame.key.set_repeat()         # a held key must not roll twice
        if wire:
            self.catch_up(wire.log)

    # -- where things go; the phone has its own layout -----------------------------
    def new_die(self):
        return Die()

    def spots(self, n):
        """Places in the tray for n dice to land without touching."""
        cells = [(185 + 210 * c, 285 + 175 * r) for r in range(2) for c in range(3)]
        return [(x + random.uniform(-38, 38) + 55, y + random.uniform(-20, 20))
                for x, y in random.sample(cells, n)]

    def rail_spot(self, k):
        """Middle of place k for kept dice, and how big they are there."""
        return (RAIL[0] + 55 + 100 * k, RAIL[1] + 34), KEPT

    def off_spot(self, i):
        """Where player i's die lands in the roll-off."""
        n = len(self.game.players)
        return 445 + (i - (n - 1) / 2) * min(150, 700 / n), 360

    # -- helpers ---------------------------------------------------------------
    def wait(self, seconds, then, mode="busy"):
        self.mode, self.timer, self.after = mode, seconds, then

    def say(self, text, sub="", seconds=1.6, color=CREAM):
        self.banner = [text, sub, 0.0, seconds, color]

    def record(self, kind, value, player, detail=""):
        """Offer a result to the record book. Only people set records."""
        if player.cpu or self.wire and self.wire.watching:
            return
        if self.game.rules.house:
            detail += ", house rules" if detail else "house rules"
        if self.app.records.offer(kind, value, player.name, detail):
            self.broken.add(kind)
            old = self.before[kind]
            if old is not None and beats(kind, value, old):     # stay quiet while the book is new
                self.toast = [f"New record!  {KINDS[kind][0]}: {shown(kind, value)}", 0.0]

    @property
    def rules(self):
        return self.game.rules

    @property
    def settled(self):
        return not any(d.throw or d.glide for d in self.dice)

    @property
    def human(self):
        """Whether it is the turn of a person at this PC."""
        return (self.seat is not None and not self.game.players[self.seat].cpu
                and (not self.wire or self.wire.owns(self.seat)))

    @property
    def leads(self):
        """Whether this PC runs the computer players and the roll-off; online the server does."""
        return not self.wire

    # -- moves -------------------------------------------------------------------
    # Every move goes through do(). Online the server checks it, adds the dice it
    # rolled and sends it to every player's device, which then all make the same move.
    def do(self, move, dice=()):
        if self.wire:
            if not self.wire.on:
                return
            self.asked = True
            self.wire.ask(self.step, move, sorted(dice))
        else:
            self.make(move, dice)

    def make(self, move, dice):
        self.step += 1
        self.asked, self.preview = False, None
        self.selected = set(dice)
        if self.hand and not self.hand.thrown:
            self.hand = None
        {"rolloff": self.roll_off, "roll": self.roll, "keep": self.keep_and_roll,
         "bank": self.bank, "chase": self.chase}[move]()

    def allowed(self, move, dice):
        game = self.game
        if move in ("rolloff", "roll"):
            return self.mode == ("off_wait" if move == "rolloff" else "ready")
        if self.mode != "choose":
            return False
        if move == "chase":
            return game.straight_chance() is not None
        if move not in ("keep", "bank") or len(set(dice)) != len(dice) or not set(dice) <= set(game.active):
            return False
        found = game.score_of(dice)
        return bool(found) and (move == "keep" or game.can_bank(game.turn_points + found.points))

    @property
    def idle(self):
        return self.mode in ("off_wait", "ready", "choose", "over")

    def share_picks(self):
        if self.wire:
            self.wire.select(self.step, sorted(self.selected))

    def listen(self):
        """Handle what has arrived from the server."""
        wire = self.wire
        wire.poll()
        try:
            self.follow()
            if self.app.scene is not self:
                return
            while wire.sels:
                msg = wire.sels.popleft()
                dice = net.read_dice(msg.get("dice"))
                if msg.get("g") == wire.game_no and type(msg.get("n")) is int:
                    self.preview = msg["n"], dice
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            self.app.leave_network("Lost step with the server, so the game had to stop. You can go back to it.")
            return
        if self.preview and self.mode == "choose" and self.preview[0] == self.step:
            if not self.human and set(self.preview[1]) <= set(self.game.active):
                if set(self.preview[1]) != self.selected:
                    self.sounds.play("pick")
                self.selected = set(self.preview[1])
            self.preview = None
        self.hear_room()

    def notify(self, text, brief=False):
        self.toast = [text, .5 if brief else 0.0]

    def follow(self):
        """Replay the server's messages in order, each once we are ready."""
        wire = self.wire
        if not self.behind and sum(m["t"] == "act" for m in wire.stream) > 6:
            self.behind = True
            wire.say(t="again")
        if any(m["t"] == "lobby" for m in wire.stream):     # the game has ended: no need to show the rest of it
            while wire.stream[0]["t"] != "lobby":
                wire.stream.popleft()
            wire.take(wire.stream.popleft())
            self.app.go_lobby()
            return
        while wire.stream and self.hold <= 0:
            msg = wire.stream[0]
            kind = msg["t"]
            if not self.idle and (kind in ("act", "off") or kind == "start" and "log" not in msg):
                return
            if kind == "act":
                move, dice = msg["do"], net.read_dice(msg["dice"])
                if msg["n"] != self.step or not self.allowed(move, dice):
                    raise ValueError("out of step")
                if move in ("keep", "bank") and not self.human and self.selected != set(dice):
                    self.selected, self.hold = set(dice), .7
                    self.sounds.play("pick")
                    return
                wire.stream.popleft()
                self.game.rng.rolls.extend(net.read_dice(msg["rolls"], 6, 1))
                self.make(move, dice)
                continue
            wire.stream.popleft()
            if kind == "off":
                if self.mode != "off_wait" or msg["n"] != self.step or msg["seat"] not in self.to_throw:
                    raise ValueError("out of step")
                self.throw_off(msg["seat"], net.read_dice([msg["face"]], 6, 1)[0])
                continue
            wire.take(msg)
            if kind == "start":
                self.app.go_table(wire)
                return
            if kind == "redo":
                self.asked = False
            elif kind not in ("owner", "watchers"):
                self.someone_moved(kind, msg)

    def someone_moved(self, kind, msg):
        if kind != "away":
            self.game.players[msg["seat"]].cpu = kind == "cpu"
        super().someone_moved(kind, msg)

    def catch_up(self, log):
        """Come into a game under way: take in all that happened before, at once."""
        game, rail = self.game, []
        for msg in log:
            if msg["t"] != "act":
                self.someone_moved(msg["t"], msg)
                continue
            move, dice = msg["do"], net.read_dice(msg["dice"])
            if msg["n"] != self.step:
                raise ValueError("out of step")
            game.rng.rolls.extend(net.read_dice(msg["rolls"], 6, 1))
            self.step += 1
            player = game.player
            if move == "rolloff":
                rolls, self.contenders = game.roll_off(self.contenders)
                self.off_rolls.update(rolls)
                if len(self.contenders) == 1:
                    game.set_first(self.contenders[0])
                continue
            turns = len(player.history)
            if move == "chase":
                game.chase_straight()
            else:
                if move in ("keep", "bank"):
                    rail += sorted((game.values[d], d) for d in dice)
                    game.keep(dice)
                if move == "bank":
                    game.bank()
                else:
                    if len(rail) == 6:
                        rail = []
                    game.roll()
            if game.phase == BUST:
                game.end_bust()
            if len(player.history) > turns:
                rail = []
        self.toast = None
        if len(self.contenders) > 1:            # tied so far, or some still have to throw
            for i, face in self.off_rolls.items():
                self.lay(i, face, self.off_spot(i), self.paints[i])
                self.dice[i].dim = i not in self.contenders
            for i, face in self.wire.thrown:
                if i not in self.to_throw:
                    raise ValueError("out of step")
                self.thrown[i] = face
                self.lay(i, face, self.off_spot(i), self.paints[i])
            return
        self.start_turn()
        if game.phase == CHOOSE:
            self.mode = "choose"
            for k, (face, d) in enumerate(rail):
                self.lay(d, face, self.rail_spot(k)[0], self.paints[self.seat])
                self.dice[d].kept, self.dice[d].side = True, self.rail_spot(k)[1]
            self.kept = len(rail)
            for d, spot in zip(game.active, self.spots(len(game.active))):
                self.lay(d, game.values[d], spot, self.paints[self.seat])

    def lay(self, i, face, spot, paint):
        """Put a die down without throwing it."""
        die = self.dice[i]
        die.reset()
        die.shown, die.pos, die.r, die.paint = True, spot, dice3d.FACE_UP[face], paint

    # -- who goes first ----------------------------------------------------------
    # Everyone throws their own die, computers by themselves. Then the move "rolloff" takes it from there.
    @property
    def to_throw(self):
        return [i for i in self.contenders if i not in self.thrown] if len(self.contenders) > 1 else []

    @property
    def thrower(self):
        """Who may throw their die on this device now, or None."""
        if self.mode != "off_wait" or self.asked or not self.to_throw:
            return None
        if not self.wire:
            first = self.to_throw[0]
            return None if self.game.players[first].cpu else first
        return self.wire.you if self.wire.on and "throw" in self.wire.can and self.wire.you in self.to_throw else None

    def throw_mine(self):
        if self.thrower is None:
            return
        if self.wire:
            self.asked = True
            self.wire.ask(self.step, "throw", [])
        else:
            self.throw_off(self.thrower, self.game.rng.randint(1, 6))

    def throw_off(self, i, face):
        start = None
        if self.hand and i in self.hand.which:
            if self.hand.thrown:
                start = self.hand.dice[0].pos
            self.hand = None
        if self.wire and i == self.wire.you:
            self.asked = False
        self.thrown[i], self.timer = face, .7
        self.dice[i].paint = self.paints[i]
        if start is None:
            self.sounds.play("shake")
        self.dice[i].toss(face, self.off_spot(i), 0 if start else .35, start)

    def roll_off(self):
        rolls, top = self.game.roll_off(self.contenders, {} if self.wire else self.thrown)
        self.off_rolls.update(rolls)
        late = [i for i in rolls if self.thrown.get(i) != rolls[i]]     # all of them with an older server
        self.contenders, self.thrown, self.hand = top, {}, None
        def go():
            for k, i in enumerate(late):
                self.dice[i].paint = self.paints[i]
                self.dice[i].toss(rolls[i], self.off_spot(i), k * .05)
            self.mode = "off_roll"
        if not late:
            go()
            return
        self.sounds.play("shake")
        for i in late:
            self.dice[i].shown = False
        self.wait(.5, go)

    def off_say(self):
        """(what to do in the roll-off, whether it is up to someone here)"""
        if self.thrower is not None:
            return "Roll your die" if self.wire else f"{self.game.players[self.thrower].name}, roll your die", True
        if self.wire and self.mode == "off_wait":
            late = [self.game.players[i].name for i in self.to_throw if i != self.wire.you]
            if "throw" not in self.wire.can or not late:
                return "The dice are on their way…", False
            return f"Waiting for {late[0]}" + (f" and {len(late) - 1} more" if len(late) > 1 else ""), False
        return "Everyone rolls one die. Highest goes first.", False

    def off_done(self):
        for i in range(len(self.game.players)):
            self.dice[i].dim = i not in self.contenders
        if len(self.contenders) > 1:
            self.mode, self.timer = "off_wait", 1.0
            return
        first = self.contenders[0]
        self.game.set_first(first)
        self.sounds.play("hot", .7)
        self.wait(2.2, self.start_turn, "off_won")

    # -- turns -------------------------------------------------------------------
    def start_turn(self):
        if self.game.phase == OVER:
            self.finish()
            return
        self.seat = self.game.current
        for d in self.dice:
            d.shown = False
            d.reset()
            d.paint = self.paints[self.seat]
        self.needed = None
        self.selected.clear()
        self.kept = 0
        self.plan = None
        self.mode = "ready"
        self.timer = .8

    # -- shaking the dice ----------------------------------------------------------
    def throwable(self):
        """(dice to take in the hand, whose, what throwing them does), or None if I may not throw now."""
        game = self.game
        if self.thrower is not None:
            return [self.thrower], self.thrower, self.throw_mine
        if self.seat is None or not self.human or self.asked:
            return None
        if self.mode == "ready":
            return list(game.active), self.seat, lambda: self.do("roll")
        if self.mode == "choose" and self.selected and game.score_of(self.selected):
            rest = [i for i in game.active if i not in self.selected]
            return rest or list(range(6)), self.seat, lambda: self.do("keep", self.selected)
        return None

    def take_up(self, pos, phone=False):
        what = self.throwable()
        if what:
            which, whose, throw = what
            dice = [self.new_die() for _ in which]
            for die in dice:
                die.shown, die.paint = True, self.paints[whose]
                die.r = dice3d.FACE_UP[random.randint(1, 6)]
            self.hand = Hand(which, dice, throw, pos, phone)
            self.hand.update(.001, pos, self.sounds)

    def reach(self):
        """Pressing the felt takes the dice in the hand."""
        if self.ui.click and self.ui.over(FELT) and not self.hand:
            self.take_up(self.ui.mouse)

    def jolt(self):
        """The phone was shaken."""
        self.jolts = [t for t in self.jolts if self.age - t < .9] + [self.age]
        if self.hand and self.hand.phone:
            self.hand.still = 0
        elif not self.hand and len(self.jolts) >= 3:
            self.take_up(self.middle, True)
            if self.hand:
                self.sounds.play("shake")

    middle = 445, 370                   # where dice are while the phone is shaken

    def shake(self, dt):
        """The dice in the hand."""
        hand, ui = self.hand, self.ui
        if hand.thrown:
            if not self.asked:          # the server did not agree
                self.hand = None
            return
        what = self.throwable()
        if self.app.overlay or not what or what[0] != hand.which:
            self.hand = None
            return
        if hand.phone:
            x, y = self.middle
            swing = 60 if hand.still < .2 else 0
            hand.update(dt, (x + swing * math.sin(self.age * 31), y + swing * math.sin(self.age * 23)), self.sounds)
            go = done = hand.still > .4
        else:
            done, go = not ui.held, hand.moved >= hand.ENOUGH
            if not done:
                hand.update(dt, ui.mouse, self.sounds)
        if done:
            self.hand, self.jolts = hand if go else None, []
            if go:
                hand.thrown = True
                hand.throw()

    def roll(self):
        if self.hand:                   # shaken already
            self.throw()
            return
        self.sounds.play("shake")
        self.mode = "busy"
        for i in self.game.active:
            if self.dice[i].shown and not self.dice[i].kept:
                self.dice[i].glide_to(self.dice[i].start, time=.4)
        self.wait(.55, self.throw)

    def throw(self):
        if self.kept == 6:
            self.kept = 0
            for d in self.dice:
                d.shown = False
        values = self.game.roll()
        hand, self.hand = self.hand, None
        for k, (i, spot) in enumerate(zip(values, self.spots(len(values)))):
            self.dice[i].toss(values[i], spot, k * .045, hand and hand.dice[k].pos)
        self.mode = "rolling"

    def bust_line(self):
        points = self.game.turn_points
        return f"{points:,} points lost" if points else "Nothing scored"

    def landed(self):
        game = self.game
        self.plan = None
        self.timer = .7
        if game.phase == BUST:
            lost = self.bust_line()
            if game.turn_points:
                self.record("bust", game.turn_points, game.player, f"on roll {game.turn_rolls}")
            if self.needed:
                lost = f"Needed a {self.needed}" + (f". {lost}" if game.turn_points else "")
            for i in game.active:
                self.dice[i].dim = True
            self.sounds.play("bust")
            self.say("Bust", lost, 1.9, (240, 140, 120))
            def on():
                game.end_bust()
                self.start_turn()
            self.wait(1.9, on, "bust")
        else:
            self.mode = "choose"
            if self.needed:
                self.sounds.play("hot")
                self.say("Straight!", "1,500 points, and all six dice are yours to roll again", 1.6, BRASS)
                self.selected = set(game.active)
                self.timer = 1.8
        self.needed = None

    def chase(self):
        """Re-roll one of the matching dice, hoping to complete the straight."""
        self.selected.clear()
        self.needed = self.game.straight_chance()[1]
        die = self.game.chase_straight()
        spot = self.dice[die].pos
        self.sounds.play("shake")
        self.dice[die].glide_to(self.dice[die].start, time=.4)
        def go():
            self.dice[die].toss(self.game.values[die], spot, 0)
            self.mode = "rolling"
        self.wait(.7, go)

    def pick(self, die):
        """Click a die. Dice that only score as a set come and go as a set."""
        game, face = self.game, self.game.values[die]
        twins = [d for d in game.active if game.values[d] == face]
        if die in self.selected:
            self.selected.discard(die)
            left = [d for d in twins if d in self.selected]
            if face not in (1, 5) and len(left) < 3 <= len(twins):
                self.selected -= set(twins)
        elif face not in (1, 5) and len(twins) >= 3:
            self.selected |= set(twins)
        else:
            self.selected.add(die)
        self.sounds.play("pick")
        self.share_picks()

    def pick_best(self):
        keep, _ = best(self.game.values.values(), self.game.rules)
        keep = list(keep)
        self.selected.clear()
        for d, face in self.game.values.items():
            if face in keep:
                keep.remove(face)
                self.selected.add(d)
        self.sounds.play("pick")
        self.share_picks()

    def set_aside(self):
        """Keep the selected dice and slide them up to the rail."""
        chosen = sorted(self.selected, key=lambda d: self.game.values[d])
        faces = {d: self.game.values[d] for d in chosen}
        found = self.game.keep(chosen)
        player = self.game.player
        self.record("roll", found.points, player, " + ".join(label for label, _ in found.parts))
        if self.game.hot:
            self.record("hot", self.game.turn_hots, player)
        for d in chosen:
            die = self.dice[d]
            die.r = dice3d.FACE_UP[faces[d]]
            die.kept = True
            die.glide_to(*self.rail_spot(self.kept))
            self.kept += 1
        self.selected.clear()

    def keep_and_roll(self):
        self.set_aside()
        if self.game.hot:
            self.sounds.play("hot")
            self.say("Hot dice!", "All six scored. Roll them all again.", 1.5, BRASS)
            if self.hand:
                self.roll()
            else:
                self.wait(1.5, self.roll)
        else:
            self.roll()

    def bank(self):
        game, player = self.game, self.game.player
        was_final = game.final_by is not None
        self.set_aside()
        points = game.turn_points
        self.record("turn", points, player,
                    f"{game.turn_rolls} roll{'s' if game.turn_rolls > 1 else ''}")
        game.bank()
        self.sounds.play("bank")
        self.say(f"+{points:,}", f"{player.name} has {player.total:,}", 1.4)
        if game.final_by is not None and not was_final:
            def final():
                self.sounds.play("final")
                self.say("Final round", f"Everyone else gets one turn to beat {player.total:,}", 2.8, BRASS)
                self.wait(2.8, self.start_turn)
            self.wait(1.4, final)
        else:
            self.wait(1.4, self.start_turn)

    def finish(self):
        self.mode = "over"
        self.seat = None
        if len(self.game.winners) == 1:
            winner = self.game.winners[0]
            second = max((p for p in self.game.players if p is not winner), key=lambda p: p.total)
            margin = winner.total - second.total
            self.record("win", winner.total, winner, f"against {second.name}")
            self.record("margin", margin, winner, f"{winner.total:,} to {second.total:,}")
            self.record("close", margin, winner, f"{winner.total:,} to {second.total:,}")
            self.record("quick", len(winner.history), winner, f"with {winner.total:,}")
            i = self.game.players.index(winner)
            if self.bots and not self.wire and i == self.mine:
                self.app.beat("dice", self.rules.level)
            if self.bots and (not self.wire or self.wire.owns(i)):
                self.record("level", RANKS.index(self.rules.level) + 1, winner, f"{winner.total:,} to {second.total:,}")
        winners = self.game.winners
        self.podium = Podium(self.app, ranked([e._replace(score=f"{p.total:,}") for e, p in zip(self.entries, self.game.players)],
                                              [p.total for p in self.game.players]),
                             f"{winners[0].name} wins!" if len(winners) == 1 else "It’s a tie!", not self.app.SHOW)

    @property
    def entries(self):
        """The players as the show around the game needs them."""
        return [Entry(p.name, f"{self.rules.level} computer" if p.cpu else "", "dice", skin, (body, pips))
                for p, (body, pips, skin) in zip(self.game.players, self.paints)]

    def versus(self):
        computers = f" · {self.rules.level} computers" if self.bots else ""
        return Versus(self.app, self.entries, "10,000", f"First to {WINNING_SCORE:,}{computers}", "Get ready to roll!")

    # -- every frame -------------------------------------------------------------
    def update(self, dt):
        if self.wire:
            self.listen()
            if self.app.scene is not self:
                return
            self.hold = max(0, self.hold - dt)
        self.age += dt
        if self.hand:
            self.shake(dt)
        robot = self.leads and not self.asked and self.seat is not None and self.game.player.cpu
        for i, d in enumerate(self.dice):
            d.update(dt, i in self.selected, self.sounds)
        if self.banner:
            self.banner[2] += dt
            if self.banner[2] >= self.banner[3]:
                self.banner = None
        if self.toast:
            self.toast[1] += dt
            if self.toast[1] >= 3:
                self.toast = None
        self.timer = max(0, self.timer - dt)
        if self.mode in ("busy", "bust", "off_won"):
            if self.timer <= 0:
                self.after()
        elif self.mode == "off_roll" and self.settled:
            self.off_done()
        elif self.mode == "rolling" and self.settled:
            self.landed()
        elif self.mode == "off_wait" and self.leads:
            left = self.to_throw
            if not left and self.settled:
                self.do("rolloff")
            elif left and self.game.players[left[0]].cpu and self.timer <= 0:
                self.throw_off(left[0], self.game.rng.randint(1, 6))
        elif self.mode == "ready" and robot and self.timer <= 0:
            self.do("roll")
        elif self.mode == "choose" and robot and self.timer <= 0:
            if self.plan is None and ai.wants_straight(self.game):
                self.do("chase")
            elif self.plan is None:
                self.plan = ai.decide(self.game)
                self.selected = set(self.plan[0])
                self.sounds.play("pick")
                self.share_picks()
                self.timer = 1.0
            else:
                self.do("bank" if self.plan[1] else "keep", self.plan[0])

    def draw(self):
        ui = self.ui
        ui.screen.blit(self.app.backdrop("table"), (0, 0))
        if self.mode.startswith("off") or self.seat is None and self.mode == "busy":
            self.draw_roll_off()
        self.draw_pad()
        self.draw_controls()
        if self.throwable() and not self.hand and self.mode in ("off_wait", "ready"):
            ui.text("Hold the mouse button here, shake, and let go to throw", 445, 602, "ui", 17, SOFT, "center", 170)
        self.reach()
        self.draw_dice()
        self.draw_banner()

    def draw_dice(self):
        if self.app.overlay and self.hand and not self.hand.thrown:
            self.hand = None            # the menu was opened
        held = self.hand.which if self.hand else ()
        for i in sorted((i for i in range(6) if self.dice[i].shown and i not in held), key=lambda i: self.dice[i].pos[1]):
            self.dice[i].draw(self.ui, i in self.selected)
        if self.hand:
            for die in self.hand.dice:
                die.draw(self.ui, False)

    def draw_roll_off(self):
        ui, players = self.ui, self.game.players
        n = len(players)
        step = min(150, 700 / n)
        for i, p in enumerate(players):
            x = 445 + (i - (n - 1) / 2) * step
            live = i in self.contenders or self.mode in ("off_roll", "busy")
            name = ui.fit(p.name, "bold", 18, step - 10)
            ui.text(name, x, 445, "bold", 18, BRASS if i == self.thrower else CREAM if live else (110, 150, 146), "center")
        if self.mode == "off_won":
            ui.text(f"{players[self.contenders[0]].name} goes first", 445, 540, "display", 34, BRASS, "center")
        elif self.mode == "off_wait" and self.off_rolls:
            ui.text("Tie for highest. Those players roll again.", 445, 540, "display", 26, CREAM, "center")

    def pick_by_hand(self):
        ui, game = self.ui, self.game
        for i in game.active:
            x, y = self.dice[i].pos
            size = self.dice[i].size
            if ui.clicked((x - size * .65, y - size * .75, size * 1.3, size * 1.4)):
                self.pick(i)
        for face in range(1, 7):
            if ui.take((pygame.K_0 + face, pygame.K_KP1 + face - 1)):
                same = [d for d in game.active if game.values[d] == face]
                free = [d for d in same if d not in self.selected]
                if same:
                    self.pick((free or same)[0])

    def draw_parts(self, found):
        ui = self.ui
        parts = "   +   ".join(f"{label}  =  {points:,}" for label, points in found.parts)
        w = ui.width(parts, "bold", 19) + 36
        ui.box((445 - w / 2, 580, w, 36), FELT_DARK, 18)
        ui.text(parts, 445, 597, "bold", 19, CREAM, "center")

    def straight_button(self, choosing):
        """Offer the one-die-off-a-straight re-roll. True if it was taken."""
        chance = self.game.straight_chance() if choosing else None
        if chance and self.ui.button((255, 82, 380, 50), f"Go for the straight: roll a {chance[1]} or bust",
                                     size=19, key=(pygame.K_s,)):
            self.do("chase")
            return True
        return False

    def draw_controls(self):
        ui, game = self.ui, self.game
        if self.mode == "over":
            return
        if self.seat is None:
            ui.text("Who goes first?", 34, 696, "display", 28)
            text, mine = self.off_say()
            ui.text(ui.fit(text, "bold" if mine else "ui", 18, 590), 34, 734, "bold" if mine else "ui", 18, BRASS if mine else SOFT)
            if ui.button((640, 682, 220, 72), "Roll your die", mine, True, 21, ROLL_KEYS + BANK_KEYS):
                self.throw_mine()
            return

        player = game.players[self.seat]
        choosing = self.mode == "choose" and self.human and not self.asked
        if choosing:
            self.pick_by_hand()
        found = game.score_of(self.selected) if self.selected and self.mode == "choose" else None
        gain = found.points if found else 0
        turn = game.turn_points + gain if game.current == self.seat else 0
        may_bank = choosing and found and game.can_bank(turn)

        hint = ""
        if self.mode == "ready" and self.human:
            hint = "Roll all six dice"
        elif choosing:
            if not self.selected:
                hint = "Pick the dice you want to keep"
            elif not found:
                hint = "Every die you keep has to score"
            elif not may_bank:
                hint = f"Need {game.rules.opening_min:,} to get on the board"
            elif player.total + turn < game.leader_total and game.final_by is not None:
                hint = f"{game.leader_total - player.total - turn:,} short of the lead"
            else:
                hint = "Roll on, or bank it"
        elif player.cpu and self.mode in ("ready", "choose", "rolling"):
            hint = f"{game.rules.level.title()} computer is playing"
        elif not self.human and self.mode in ("ready", "choose"):
            away = self.wire and not self.wire.players[self.seat][4]
            hint = f"{player.name} is away" if away else f"Waiting for {player.name}"
        ui.text(ui.fit(f"{player.name}’s turn", "display", 28, 310), 34, 696, "display", 28)
        ui.text(hint, 34, 734, "ui", 18, SOFT)

        ui.text("This turn", 405, 684, "ui", 16, SOFT, "center")
        ui.text(f"{turn:,}", 405, 722, "display", 42, BRASS if turn else SOFT, "center")
        if found:
            self.draw_parts(found)

        if self.straight_button(choosing):
            return
        if ui.button((476, 692, 104, 52), "Best pick", choosing, size=17, key=(pygame.K_a,)):
            self.pick_best()
        left = len(game.active) - len(self.selected) or 6
        ready = self.mode == "ready" and self.human and not self.asked
        label = f"Roll {left if choosing and found else len(game.active)}"
        roll = ui.button((592, 682, 130, 72), label, bool(ready or choosing and found), True, 23, ROLL_KEYS)
        bank = ui.button((732, 682, 130, 72), f"Bank {turn:,}" if may_bank else "Bank",
                         bool(may_bank), True, 23 if turn < 1000 else 20, BANK_KEYS)
        if roll:
            self.do("roll") if ready else self.do("keep", self.selected)
        elif bank:
            self.do("bank", self.selected)

    def pad_lines(self, player):
        """A player's column on the pad, worked like a sum on paper:
        (kind, text) with kind "total", "add" or "bust"."""
        style, lines, before = self.app.settings.busts, [], 0
        for k, total in enumerate(player.history):
            if total is not None:
                if before:
                    lines.append(("add", f"+ {total - before:,}"))
                lines.append(("total", f"{total:,}"))
                before = total
            elif style != "hide":
                lost = player.lost.get(k, 0) if style == "points" else 0
                lines.append(("bust", f"bust −{lost:,}" if lost else "bust"))
        return lines

    def draw_pad(self):
        ui, game = self.ui, self.game
        x, y, w, _ = PAD
        n = len(game.players)
        ui.text("Score", x + 24, y + 44, "handb", 26, INK)
        final = game.final_by is not None
        ui.text(f"final round, beat {game.leader_total:,}" if final else "first to 10,000",
                x + w - 22, y + 48, "hand", 15, RED if final else FADED, "midright")
        top, row = y + 78, 52
        for i, p in enumerate(game.players):
            cy = top + i * row + 20
            active = i == self.seat
            if active:
                ui.box((x + 10, cy - 22, w - 20, 48), (250, 218, 140), 8)
            total = f"{p.total:,}"
            room = w - 60 - ui.width(total, "handb", 23)
            ui.text(ui.fit(p.name, "handb" if active else "hand", 20, room), x + 24, cy - 4,
                    "handb" if active else "hand", 20, INK)
            ui.text(total, x + w - 24, cy - 4, "handb", 23, INK, "midright")
            ui.line(x + 24, cy + 18, x + w - 24, cy + 18, (214, 204, 178), 3)
            share = min(1, p.total / WINNING_SCORE)
            if share:
                ui.line(x + 24, cy + 18, x + 24 + (w - 48) * share, cy + 18,
                        RED if share == 1 else INK, 3)

        top += n * row + 14
        col = (w - 32) / n
        size = 16 if n <= 4 else 13 if n == 5 else 11
        pitch = 21
        rows = int((PAD[1] + PAD[3] - 18 - top - 28) // pitch)
        for i, p in enumerate(game.players):
            cx = x + 16 + col * (i + .5)
            ui.text(ui.fit(p.name, "hand", size - 1, col - 6), cx, top + 8, "hand", size - 1, FADED, "center")
            if i:
                ui.line(cx - col / 2, top, cx - col / 2, top + 28 + rows * pitch, PAPER_LINE)
            shown = self.pad_lines(p)[-rows:]
            if shown and shown[0][0] == "add":      # its first number has scrolled off
                shown = shown[1:]
            last = max((k for k, line in enumerate(shown) if line[0] == "total"), default=-1)
            half = ui.width("+ 1,000", "hand", size) / 2
            for k, (kind, text) in enumerate(shown):
                cy = top + 28 + pitch * (k + .5)
                if kind == "bust":
                    if ui.width(text, "hand", size - 2) > col - 6:
                        text = text.removeprefix("bust ")
                    ui.text(text, cx, cy, "hand", size - 2, RED, "center")
                    continue
                ui.text(text, cx + half, cy, "handb" if k == last else "hand", size,
                        INK if kind == "add" or k == last else FADED, "midright")
                if k and shown[k - 1][0] == "add":
                    ui.line(cx - half, cy - pitch / 2, cx + half, cy - pitch / 2, INK, 1.4)
        ui.line(x + 16, top + 24, x + w - 16, top + 24, PAPER_LINE, 2)

        self.pad_buttons()

    def pad_buttons(self):
        ui = self.ui
        names = ["scoring", "chat", "menu"] if self.app.talks else ["scoring", "menu"]
        w = (372 - self.app.emoji_room - 12 * len(names)) / len(names)
        for k, name in enumerate(names):
            new = name == "chat" and self.app.line.news
            if ui.button((890 + (w + 12) * k, 718, w, 44), self.app.chat_label if name == "chat" else name.title(),
                         primary=bool(new), size=17):
                self.app.overlay, self.kick = name, None

    def draw_banner(self):
        ui = self.ui
        if self.toast:
            text, age = self.toast
            text = ui.fit(text, "bold", 19, 680)
            a = int(255 * max(0, min(1, age / .2, (3 - age) / .4)))
            w = ui.width(text, "bold", 19) + 44
            ui.box((445 - w / 2, 158, w, 40), BRASS, 20, (122, 84, 34), 2, a)
            ui.text(text, 445, 177, "bold", 19, DARK, "center", a)
        if not self.banner:
            return
        text, sub, age, total, color = self.banner
        a = max(0, min(1, age / .15, (total - age) / .25))
        ui.box((FELT[0], 300, FELT[2], 150), (12, 30, 30), 0, alpha=int(225 * a))
        ui.text(text, 445, 356 + 10 * (1 - a), "display", 60, color, "center", int(255 * a))
        ui.text(sub, 445, 416, "ui", 21, CREAM, "center", int(255 * a))

    @property
    def news(self):
        n = len(self.broken)
        return f"{n} new record{'s' if n > 1 else ''} this game" if n else ""

    def draw_result(self, dt):
        ui, show = self.ui, self.podium
        show.draw(dt, self.news)
        if not show.done:
            if self.app.any_press():
                show.skip()
        elif ui.button((58, 724, 190, 54), self.after_label, size=18):
            self.after_game()
        elif ui.button((260, 724, 140, 54), "Records", size=18):
            self.app.show_records()
        elif not self.decides:
            ui.text(f"Waiting for {self.wire.runner}…", 1222, 750, "ui", 20, SOFT, "midright")
        elif ui.button((982, 718, 240, 62), "Play again", primary=True, size=23, key=BANK_KEYS + ROLL_KEYS):
            self.play_again()

    # -- when it is over -----------------------------------------------------------
    @property
    def after_label(self):
        return "Change setup" if not self.wire else "Back to room" if self.decides else "Leave"

    def after_game(self):
        self.end_for_all() if self.wire and self.decides else self.quit_game()

    def play_again(self):
        if self.wire:
            self.wire.say(t="start")            # the answer brings everyone to a new table
        else:
            self.app.go_table()

    def quit_game(self):
        """Leave the table. Online the others play on."""
        if self.wire:
            self.wire.leave()
            self.app.go_lobby()
        else:
            self.app.go_setup()


class FreeRoll(Table):
    """One player keeps rolling until they bust. A run is graded on what it had built up."""
    TOP = 11                            # runs listed on the pad

    def __init__(self, app):
        super().__init__(app)
        name, _, body, pips = app.settings.me
        # The minimum first score is about banking, which there is none of here.
        rules = replace(app.settings.rules, opening=False)
        self.game = Game([Player(name.strip() or "Player 1")], rules)
        self.paints = [(body, pips, app.settings.skin)]
        self.top = []                   # best runs so far: (points, rolls)
        self.runs = self.sum = 0
        self.start_turn()

    def record(self, *_):
        """The game's own records are not for practice; see landed()."""

    def bust_line(self):
        game = self.game
        return f"{game.turn_points:,} points in {game.turn_rolls} rolls" if game.turn_points else "Nothing scored"

    def landed(self):
        game = self.game
        if game.phase == BUST:
            points, rolls = game.turn_points, game.turn_rolls
            high = self.top[0][0] if self.top else 0
            self.runs += 1
            self.sum += points
            self.top = sorted([*self.top, (points, rolls)], key=lambda t: -t[0])[:self.TOP]
            detail = f"{rolls} rolls" + (f", {game.turn_hots} hot dice" if game.turn_hots else "")
            if game.rules.house:
                detail += ", house rules"
            if points and self.app.records.offer("free", points, game.player.name, detail):
                self.toast = [f"Your highest free roll ever!  {points:,}", 0.0]
            elif points > high and self.runs > 1:
                self.toast = [f"Highest this time!  {points:,}", 0.0]
        super().landed()

    def draw_controls(self):
        ui, game = self.ui, self.game
        choosing = self.mode == "choose"
        if choosing:
            self.pick_by_hand()
        found = game.score_of(self.selected) if self.selected and choosing else None
        run = game.turn_points + (found.points if found else 0)
        ready = self.mode == "ready"
        hint = ("Roll until you bust" if ready else "" if not choosing
                else "Pick the dice you want to keep" if not self.selected
                else "Roll on" if found else "Every die you keep has to score")
        ui.text("Free roll", 34, 696, "display", 28)
        ui.text(hint, 34, 734, "ui", 18, SOFT)
        ui.text("This run", 405, 684, "ui", 16, SOFT, "center")
        ui.text(f"{run:,}", 405, 722, "display", 42, BRASS if run else SOFT, "center")
        if found:
            self.draw_parts(found)
        if self.straight_button(choosing):
            return
        if ui.button((476, 692, 104, 52), "Best pick", choosing, size=17, key=(pygame.K_a,)):
            self.pick_best()
        left = len(game.active) - len(self.selected) or 6
        if ui.button((592, 682, 270, 72), f"Roll {left if found else len(game.active)}",
                     bool(ready or found), True, 23, ROLL_KEYS + ENTER_KEYS):
            self.do("roll") if ready else self.do("keep", self.selected)

    def draw_pad(self):
        ui = self.ui
        x, y, w, _ = PAD
        left, right = x + 24, x + w - 24
        ui.text("Free roll", left, y + 44, "handb", 26, INK)
        ui.text("house rules" if self.rules.house else "standard rules", right, y + 48, "hand", 15,
                FADED, "midright")
        ever = self.app.records.value("free")
        for i, (what, value) in enumerate((
                ("Runs", f"{self.runs:,}"),
                ("Average", f"{round(self.sum / self.runs):,}" if self.runs else "–"),
                ("Highest ever", f"{ever:,}" if ever else "–"))):
            cy = y + 96 + 38 * i
            ui.text(what, left, cy, "hand", 18, INK)
            ui.text(value, right, cy, "handb", 20, INK, "midright")
            ui.line(left, cy + 18, right, cy + 18, PAPER_LINE)
        ui.text("Best runs this time", left, y + 226, "handb", 19, INK)
        ui.line(left, y + 246, right, y + 246, PAPER_LINE, 2)
        for i, (points, rolls) in enumerate(self.top):
            cy, font = y + 270 + 36 * i, "handb" if i == 0 else "hand"
            ui.text(f"{i + 1}.", left, cy, "hand", 16, FADED)
            ui.text(f"{rolls} roll{'s' if rolls > 1 else ''}", left + 40, cy, "hand", 16, FADED)
            ui.text(f"{points:,}", right, cy, font, 19, INK, "midright")
        self.pad_buttons()


class Setup(Picker):
    """Players and house rules."""
    ROWS = (("full_house", "Full house", "500, or the three if higher"),
            ("three_pairs", "Three pairs", "1,000"),
            ("four_plus_pair", "Four of a kind + pair", "four of a kind + 500"),
            ("two_triples", "Two three of a kinds", "both + 1,500"),
            ("small_straight", "Small straight", "five in a row, 500"),
            ("chase_straight", "One die off a straight", "re-roll it, miss = bust"),
            ("opening", "Minimum first score", "to get on the board"))

    def __init__(self, app):
        self.app, self.ui = app, app.ui
        self.focus = None
        self.blink = 0.0
        self.editing = None             # player whose dice are being colored
        self.part = 2                   # 2 = body, 3 = pips, as in seat()
        self.hsv = [0.0, 0.0, 0.0]
        self.drag = None
        self.turn = 0.0
        pygame.key.set_repeat(400, 40)

    wire = None

    def update(self, dt):
        self.blink += dt

    def draw(self):
        ui, cfg = self.ui, self.app.settings
        ui.screen.blit(self.app.backdrop("setup"), (0, 0))
        ui.text("10,000", 58, 74, "display", 68, CREAM)
        ui.text("Six dice. Push your luck. First to ten thousand starts the final round.",
                62, 128, "ui", 19, SOFT)
        self.draw_players(ui, cfg)
        self.draw_rules(ui, cfg)
        if ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            cfg.save()
            self.app.go_home()
            return
        if ui.button((230, 722, 180, 50), self.app.online_label, size=18):
            cfg.game = "dice"
            cfg.save()
            self.app.go_lobby()
            return
        if ui.button((422, 722, 150, 50), "Free roll", size=18):
            cfg.save()
            self.app.scene = FreeRoll(self.app)
            return
        if ui.button((584, 722, 150, 50), "Records", size=18):
            self.focus = None
            self.app.show_records()
        if ui.button((982, 716, 240, 60), "Start game", True, True, 23, ENTER_KEYS):
            cfg.save()
            self.app.go_table()

    def draw_players(self, ui, cfg):
        ui.text("Players", 92, 212, "handb", 28, INK)
        ui.text("turns go down the list", 570, 216, "hand", 15, FADED, "midright")
        clicked_name = False
        if self.focus is not None:
            name = cfg.players[self.focus][0]
            for ch in ui.typed:
                if ch.isprintable() and len(name) < 12:
                    name += ch
            if ui.take((pygame.K_BACKSPACE,)):
                name = name[:-1]
            cfg.players[self.focus][0] = name
            if ui.take((pygame.K_TAB,)):
                self.focus = (self.focus + 1) % len(cfg.players)
                self.blink = 0
        remove = None
        for i, ((name, cpu, body, pips), skin) in enumerate(zip(cfg.players, cfg.wearing)):
            y = 270 + i * 62
            ui.text(f"{i + 1}.", 92, y, "hand", 21, FADED)
            field = (122, y - 24, 178, 46)
            focused = self.focus == i
            if focused or ui.over(field):
                ui.box(field, (250, 243, 224), 6, BRASS if focused else PAPER_LINE, 2)
            r = ui.text(name, 132, y - 2, "handb", 21, INK)
            if not name:
                ui.text(f"Player {i + 1}", 132, y - 2, "hand", 21, PAPER_LINE)
            if focused and self.blink % 1 < .55:
                cx = ui.page(r.topright)[0] + 2 if name else 132
                ui.line(cx, y - 15, cx, y + 13, INK, 2)
            ui.line(124, y + 24, 298, y + 24, PAPER_LINE, 1)
            if ui.clicked(field):
                self.focus, clicked_name, self.blink = i, True, 0
            if ui.button((308, y - 21, 46, 42), "", ink=True):
                self.edit(i)
            img = dice3d.still(dice3d.FACE_UP[5], ui.px(25), body=body, pips=pips, skin=ui.skins.get(skin))
            ui.screen.blit(img, img.get_rect(center=ui.pt(331, y)))
            if ui.button((362, y - 21, 130, 42), "Computer" if cpu else "Person", size=17, ink=True):
                cfg.players[i][1] = not cpu
            if ui.button((506, y - 21, 62, 42), "×", len(cfg.players) > 2, size=22, ink=True):
                remove = i
        if remove is not None:
            cfg.players.pop(remove)
            self.focus = None
        n = len(cfg.players)
        if n < MAX_PLAYERS and ui.button((122, 252 + n * 62, 150, 42), "Add player", size=17, ink=True):
            taken = {p[0] for p in cfg.players}
            name = next(f"Player {k}" for k in (n + 1, *range(1, 9)) if f"Player {k}" not in taken)
            cfg.players.append(seat(name))
        if ui.click and not clicked_name:
            self.focus = None

    # -- dice colors ---------------------------------------------------------------
    def edit(self, index):
        self.editing, self.focus, self.drag = index, None, None
        self.show_part(2)
        self.app.overlay = "dice"

    @property
    def painted(self):
        return self.app.settings.players[self.editing]

    @property
    def painting(self):
        return f"{self.painted[0].strip() or f'Player {self.editing + 1}'}’s dice"

    def show_painted(self, player):
        ui = self.ui
        r = dice3d.mul(dice3d.rot((0, 0, 1), self.turn * .7),
                       dice3d.rot((1, .35, 0), self.turn * .9 + .4))
        side = ui.px(118)
        blob = dice3d.shadow(side // 4 * 4, 2)
        ui.screen.blit(blob, blob.get_rect(center=ui.pt(464, 402)))
        img = dice3d.render(r, side, body=player[2], pips=player[3], skin=ui.skins.get(self.app.settings.wearing[self.editing]))
        ui.screen.blit(img, img.get_rect(center=ui.pt(444, 366)))

    def more_paint(self, player):
        cfg = self.app.settings
        if player is cfg.me and cfg.wear and self.ui.button((322, 548, 244, 42), f"Picture: {cfg.skin_name}", size=18, ink=True):
            cfg.next_skin()
        if self.ui.button((322, 602, 180, 50), "Use for everyone", ink=True, size=18):
            for p in cfg.players:
                p[2:] = player[2:]

    def draw_rules(self, ui, cfg):
        rules = cfg.rules
        ui.text("Computers", 680, 214, "display", 28)
        for k, level in enumerate(ai.STYLES):
            if ui.button((866 + 109 * k, 193, 101, 42), level.title(), primary=rules.level == level, size=18):
                cfg.set_rule(level=level)
        ui.text(ai.STYLES[rules.level], 680, 254, "ui", 17, (158, 196, 188))
        ui.text("House rules", 680, 300, "display", 26)
        ui.text("On" if rules.house else "Off", 1112, 300, "bold", 18, BRASS if rules.house else SOFT, "midright")
        house = ui.toggle(1126, 300, rules.house)
        if house != rules.house:
            cfg.set_rule(house=house)
        ui.line(680, 328, 1180, 328, (44, 112, 106), 2)
        alpha = 255 if rules.house else 95
        for k, (name, label, detail) in enumerate(self.ROWS):
            y = 354 + k * 44
            on = getattr(rules, name)
            ui.text(label, 680, y, "bold", 19, CREAM, alpha=alpha)
            if name != "opening":
                ui.text(detail, 1104, y, "ui", 17, (158, 196, 188), "midright", alpha)
            else:
                able = rules.house and on
                points = rules.opening_score
                if ui.button((938, y - 18, 38, 36), "−", able and points > 50, size=20):
                    cfg.set_rule(opening_score=points - 50)
                ui.text(f"{points:,}", 1021, y, "bold", 20, CREAM, "center", 255 if able else 95)
                if ui.button((1066, y - 18, 38, 36), "+", able and points < 2000, size=20):
                    cfg.set_rule(opening_score=points + 50)
            new = ui.toggle(1126, y, on, rules.house)
            if new != on:
                cfg.set_rule(**{name: new})
        if not rules.house:
            ui.text("Standard scoring only. Turn house rules on to choose extras.",
                    680, 664, "ui", 17, (158, 196, 188))


class App:
    def __init__(self, size=None):
        if os.name == "nt":
            try:                        # sharp on scaled displays, own taskbar icon
                ctypes.windll.user32.SetProcessDPIAware()
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TenThousand.Game")
            except (AttributeError, OSError):
                pass
        pygame.mixer.pre_init(44100, -16, 2, 512)
        # Not pygame.init(): that also starts game controller support, which the
        # game has no use for and which can crash event handling.
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_icon(pygame.image.load(str(ASSETS / "icon.png")))
        pygame.display.set_caption(f"10,000  v{VERSION}")
        if size is None:
            dw, dh = pygame.display.get_desktop_sizes()[0]
            k = min(dw * .86 / W, dh * .84 / H)
            size = int(W * k), int(H * k)
        self.window = size
        self.full = False
        pygame.display.set_mode(size, pygame.RESIZABLE)
        self.ui = UI()
        self.settings = Settings()
        self.ui.skins = Skins(self.settings, settings_path().with_name("skins"), self.load_skin)
        beside = Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__).parent
        own = Folder(beside.with_name("Emojis")) if TRIAL else None     # a copy for trying things out also takes those beside it
        self.ui.emotes = Emotes(self, Emojis(settings_path().with_name("emojis"), own))
        self.sounds = Sounds(self.settings)
        self.records = Records(settings_path().with_name("records.json"))
        self.updater = update.Updater()
        self.back = None                # overlay to return to from the records
        self.sure = False               # "clear records" was clicked once
        self.ui.on_tap = lambda: self.sounds.play("tap")
        self.wood = pygame.image.load(str(ASSETS / "wood.jpg")).convert()
        self.felt = pygame.image.load(str(ASSETS / "felt.png")).convert()
        self._backdrops = {}
        self.overlay = None
        self.running = True
        self.scene = Home(self)
        self.go_online()

    @staticmethod
    def load_skin(skin, path):
        try:
            return pygame.image.load(str(path)).convert_alpha()
        except (OSError, pygame.error):
            return None

    @property
    def emoji_room(self):
        """How much of the row of buttons at a table is for the one with the emojis."""
        return 50 if self.ui.emotes else 0

    # -- changing screens ------------------------------------------------------------
    def go_home(self):
        self.overlay, self.scene = None, Home(self)

    def go_setup(self):
        self.overlay, self.scene = None, Setup(self)

    series = None                       # the connection whose pro series popped up already
    TABLES = {"rummy": RummyTable, "holdem": HoldemTable, "domino": DominoTable, "spades": SpadesTable}       # those that come from the server as a view of the cards
    PLAYS = tuple(net.GAMES)            # what this device can play online

    def go_table(self, wire=None):
        self.overlay = None
        self.scene = (self.TABLES[wire.game].online(self, wire) if wire and wire.game in self.TABLES else Table(self, wire))
        self.introduce()

    # -- the show before a game (show.py) --
    SHOW = True
    intro = None                        # the players being introduced
    introduced = None                   # the last online game that was

    def introduce(self):
        """Before a new game; not when we come back into one."""
        wire = self.scene.wire
        if wire:
            game = wire.room, wire.game_no
            if self.introduced == game or wire.log or wire.thrown or wire.step:
                return
            self.introduced = game
        if self.SHOW:
            self.intro = self.scene.versus()
        elif wire:
            wire.say(t="seen")

    def any_press(self):
        """A click or a key, whatever it is for."""
        ui = self.ui
        pressed = bool(ui.click or ui.keys)
        ui.click, ui.keys, ui.typed = None, [], ""
        return pressed

    def draw_intro(self, dt):
        wire = self.scene.wire
        if wire:                        # what happens at the table waits in line
            wire.poll()
        if self.intro.done or self.any_press() or wire and (wire.ended or wire.room is None):
            self.intro = None
            if wire:
                wire.say(t="seen")
            self.scene.draw()
        else:
            self.intro.draw(dt)

    # -- the sets that can be won --
    def beat(self, game, level):
        """We won against computers here. It counts for the account that is signed in."""
        cfg, s = self.settings, f"{game}-{level}"
        if cfg.token and s not in cfg.won and [cfg.user, s] not in cfg.owed:
            cfg.owed.append([cfg.user, s])
            cfg.save()
            if self.line and self.line.on:
                self.ui.skins.claim(self.line, s)

    def earn(self, deed):
        """We did something rare here. It counts for the account that is signed in."""
        cfg = self.settings
        if cfg.token and [cfg.user, deed] not in cfg.deeds:
            cfg.deeds.append([cfg.user, deed])          # skins.py tells the server
            cfg.save()

    def avatar(self, name):
        """The avatar made for this player, which the show around a game has instead of what they play with, or ""."""
        line = self.scene.wire
        skin = line.looks.get(name, ("", "", ""))[2] if line else self.settings.face if name == self.ui.emotes.me else ""
        return skin if self.ui.skins.signature(skin) else ""

    def go_rewards(self):
        self.overlay, self.scene = None, Rewards(self)

    prize = None                        # the show about a set we have won

    gift = None                         # the show about an emoji we got

    def offer_prize(self):
        """Show an emoji we got or a set that was won, once its pictures are here and no game is going on."""
        news, scene, emojis = self.ui.skins.news, self.scene, self.ui.emotes.emojis
        if (not (news or emojis.news) or self.overlay or self.intro or isinstance(scene, Playing) and scene.mode != "over"
                or getattr(scene, "podium", None) and not scene.podium.done or getattr(scene, "stage", None)):
            return
        for key, kind, words in emojis.news:
            avatar = self.settings.face if kind == "own" else ""
            path = avatar and avatar in self.settings.large and self.ui.skins.big_path(avatar)
            if key in emojis.all and self.ui.emotes.load(key) and not (path and not path.exists()):
                self.gift = Gift(self, key, words, kind, avatar if self.ui.skins.signature(avatar) else "")
                self.overlay = "gift"
                return
        if not news:
            return
        pieces = self.settings.pieces(news[0])
        if pieces and all(self.ui.skins.get(skin) for _, skin in pieces):
            self.prize, self.overlay = Prize(self, news[0], pieces), "prize"

    def draw_prize(self, dt):
        chosen = self.prize.draw(dt)
        if chosen is None:
            return
        cfg, s = self.settings, self.prize.set
        if chosen:
            for use, skin in self.prize.pieces:
                cfg.put_on(use, skin)
            cfg.save()
        self.ui.skins.news = [n for n in self.ui.skins.news if n != s]
        if self.line:
            self.line.look(*cfg.look)
            self.line.say(t="shown", set=s)
        self.prize = self.overlay = None

    def draw_gift(self, dt):
        emojis = self.ui.emotes.emojis
        if self.gift.key not in emojis.all:     # the server has just changed it
            self.gift = self.overlay = None
        elif self.gift.draw(dt):
            emojis.news = [n for n in emojis.news if n[0] != self.gift.key]
            if self.line:
                self.line.say(t="shown", emoji=self.gift.key)
            self.gift = self.overlay = None

    def go_rummy(self):
        self.overlay, self.scene = None, RummySetup(self)

    def go_holdem(self):
        self.overlay, self.scene = None, HoldemSetup(self)

    def go_domino(self):
        self.overlay, self.scene = None, DominoSetup(self)

    def go_spades(self):
        self.overlay, self.scene = None, SpadesSetup(self)

    def go_lobby(self, note=""):
        self.overlay, self.scene = None, Lobby(self, note)

    # -- being online, on whatever screen ----------------------------------------------
    line = None                         # to the server, from signing in until the game is closed

    @property
    def online_label(self):
        """Says how many others are there."""
        n = len(self.line.people) if self.line and self.line.on else 0
        if n and self.line.hall_unread:
            return f"Chat: {self.line.hall_unread} new"
        return f"Play online ({n})" if n else "Play online"

    # -- talking, from every screen --
    in_hall = False                     # the chat on screen is that of the lobby

    @property
    def talks(self):
        """Whether there is anyone to talk to: in the room, or in the lobby while playing alone."""
        return bool(self.scene.wire or self.line and self.line.on)

    @property
    def chat_label(self):
        new = self.line.news if self.line else 0
        return f"Chat ({new})" if new else "Chat"

    @property
    def halls(self):
        """Whether we can talk to the lobby from here."""
        return not self.scene.wire or "hall" in self.scene.wire.can

    def go_online(self, password="", code=None):
        """With a password to sign in, with the code as well to make an account, and
        without either if this device is signed in."""
        self.hang_up()
        cfg = self.settings
        if password or cfg.token:
            body, pips, skin, back, face, bone = cfg.look
            self.line = net.Online(cfg.server, cfg.user.strip(), body, pips, "" if password else cfg.token, password, code, skin, back, face, self.PLAYS, bone)

    def hang_up(self):
        if self.line:
            self.line.close()
            if self.line.signed_out:
                self.settings.token = ""
                self.settings.save()
        self.line = None

    def close(self):
        """The game is being closed. The Android side calls this too."""
        self.hang_up()

    def leave_network(self, note):
        self.hang_up()
        self.go_lobby(note)

    def sign_out(self):
        self.line.say(t="signout")
        self.line.signed_out = True
        self.ui.skins.forget()
        self.ui.emotes.emojis.news = []
        self.hang_up()

    def keep_in_touch(self):
        """Listen to the server on screens that do not do so themselves."""
        if self.line and self.line.on:
            self.ui.skins.keep_up(self.line)
        if self.line and not self.scene.wire:
            self.line.poll()
            self.remember()
            if self.line.ended:
                self.hang_up()
        if self.line:
            self.hear_news(self.line)

    # -- what happens elsewhere --
    notice = None                       # [text, seconds left] at the top of any screen
    noted = None                        # the last note of the server we have seen

    def hear_news(self, line):
        """Someone came online, or said something in the lobby: worth knowing on every screen."""
        while line.arrived:
            name = line.arrived.popleft()
            self.notice = [f"{name} is online", 6.0]
            self.sounds.play("hello")
            self.nudge()
        reading = isinstance(self.scene, Lobby) and self.scene.where == "hall" or self.overlay == "chat" and self.in_hall
        while line.hall_heard:
            name, text = line.hall_heard.popleft()
            if not reading:
                self.notice = [f"{name} in the lobby: {text}", 6.0]
                self.sounds.play("pick")
                self.nudge()
        if line._note is not self.noted:
            self.noted = line._note
            if line.note and not isinstance(self.scene, Lobby):     # that one shows it by itself
                self.notice = [line.note, 6.0]

    def draw_notice(self, dt):
        if not self.notice:
            return
        text, left = self.notice
        self.notice[1] = left - dt
        if left <= dt:
            self.notice = None
        self.show_notice(text, int(255 * min(1, left / .4)))

    def show_notice(self, text, alpha):
        ui = self.ui
        text = ui.fit(text, "bold", 19, 360 if self.big_show else 900)
        w = ui.width(text, "bold", 19) + 52
        y = 730 if self.big_show else 8         # not over a title
        ui.box((W / 2 - w / 2, y, w, 42), PAPER, 21, (150, 48, 40), 2, alpha)
        ui.text(text, W / 2, y + 20, "bold", 19, INK, "center", alpha)

    @property
    def big_show(self):
        """The players are being introduced, or someone has won."""
        return bool(self.intro or getattr(self.scene, "stage", None) or getattr(self.scene, "podium", None))

    def remember(self):
        """Stay signed in from now on."""
        line, cfg = self.line, self.settings
        if line.token and (line.token, line.name) != (cfg.token, cfg.user):
            cfg.token, cfg.user = line.token, line.name
            cfg.save()

    def offer_invite(self):
        """Show an invitation, except in the middle of a game with others."""
        line, scene = self.line, self.scene
        if (line and line.on and line.invites and not self.overlay
                and not (isinstance(scene, Playing) and scene.wire and scene.mode != "over" and not scene.wire.watching)):
            self.overlay, self.shown = "invite", time.monotonic()
            self.sounds.play("final")
            self.nudge()

    def nudge(self):
        """Make the taskbar button blink if the player is looking at something else."""
        if os.name == "nt" and not pygame.key.get_focused():
            with contextlib.suppress(AttributeError, OSError, KeyError, pygame.error):
                ctypes.windll.user32.FlashWindow(pygame.display.get_wm_info()["window"], True)

    def invite_text(self):
        """(title, lines, may answer) of the invitation on screen, or None if it is gone."""
        line, scene = self.line, self.scene
        if not line or not line.invites:
            return None
        asked = line.invites[-1]
        others = [n for n in asked["names"] if n != asked["by"]]
        lines = ["Also there: " + ", ".join(others)] if others else []
        if isinstance(scene, Playing) and scene.mode != "over":
            lines.append("Joining ends the game you are playing now.")
        elif scene.wire and scene.wire.room is not None:
            lines.append("Joining takes you out of the game you are in.")
        # Not at once: it may have appeared under a finger or the mouse.
        what = f" {net.GAMES.get(asked['game'], '')}" if asked["game"] != "dice" else ""
        return f"{asked['by']} invites you to play{what}", lines, line.on and time.monotonic() - self.shown > .6

    def answer_invite(self, yes):
        asked = self.line.invites[-1]
        self.overlay = None
        if yes:
            self.go_lobby()
            self.line.join(asked["room"])
        else:
            self.line.decline(asked["room"])

    # -- scenery -------------------------------------------------------------------
    def backdrop(self, kind):
        """Wood, tray and paper: drawn once per window size."""
        if kind in self._backdrops:
            return self._backdrops[kind]
        ui, real = self.ui, self.ui.screen
        page = self.wood_page()
        ui.screen = page
        if kind == "table":
            self.tray(TRAY, FELT)
            ui.box(RAIL, FELT_DARK, 12, (12, 46, 45), 2)
            for i in range(6):
                ui.box((RAIL[0] + 28 + 100 * i, RAIL[1] + 12, 54, 54), (19, 66, 63), 10)
            self.paper(PAD)
        elif kind == "home":
            for _, (x, y, w, h) in self.scene.tiles():
                self.tray((x, y, w, h), (x + 3, y + 3, w - 6, h - 6))          # the shadow of its banner
            self.paper((58, 600, 1164, 104))
        elif kind != "wood":
            self.paper((58, 170, 542, 530))
            self.tray((632, 162, 590, 540), (650, 180, 554, 504))
        ui.screen = real
        self._backdrops[kind] = page
        return page

    def wood_page(self):
        w, h = self.ui.screen.get_size()
        k = max(w / self.wood.get_width(), h / self.wood.get_height())
        art = pygame.transform.smoothscale(
            self.wood, (math.ceil(self.wood.get_width() * k), math.ceil(self.wood.get_height() * k)))
        page = pygame.Surface((w, h)).convert()
        page.blit(art, (0, 0))
        return page

    def soft_shadow(self, r, spread=16, drop=10, alpha=170, radius=16):
        ui = self.ui
        box, m = ui.rect(r), ui.px(spread * 2)
        s = pygame.Surface((box.w + 2 * m, box.h + 2 * m), pygame.SRCALPHA)
        pygame.draw.rect(s, (8, 4, 2, alpha), (m, m, box.w, box.h), border_radius=ui.px(radius))
        s = pygame.transform.gaussian_blur(s, ui.px(spread / 2))
        ui.screen.blit(s, (box.x - m, box.y - m + ui.px(drop)))

    def tray(self, outer, inner):
        ui = self.ui
        self.soft_shadow(outer)
        ui.box(outer, (104, 65, 44), 22, (140, 94, 64), 2)
        x, y, w, h = inner
        ui.box((x - 4, y - 4, w + 8, h + 8), (46, 27, 19), 14)
        r = ui.rect(inner)
        cloth = pygame.Surface(r.size).convert()
        for cx in range(0, r.w, self.felt.get_width()):
            for cy in range(0, r.h, self.felt.get_height()):
                cloth.blit(self.felt, (cx, cy))
        # Light pools in the middle, and the wall shades the top and left edge.
        glow = pygame.Surface((48, 36))
        for gx in range(48):
            for gy in range(36):
                d = math.hypot((gx - 23) / 30, (gy - 16) / 24)
                v = max(0, min(255, int(255 * (1.04 - .42 * d * d))))
                edge = min(1, .62 + .19 * min(gx, gy * 1.2))
                glow.set_at((gx, gy), (int(v * edge),) * 3)
        cloth.blit(pygame.transform.smoothscale(glow, r.size), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        ui.screen.blit(cloth, r)

    def paper(self, r):
        ui = self.ui
        self.soft_shadow(r, 12, 8)
        x, y, w, h = r
        ui.box((x + 3, y + 4, w, h), (214, 202, 174), 4)
        ui.box(r, PAPER, 4)
        ui.box((x, y, w, 12), (150, 48, 40), 3)       # gummed strip of the pad

    # -- overlays --------------------------------------------------------------------
    def draw_overlay(self, dt):
        ui = self.ui
        if self.overlay in ("prize", "gift"):
            (self.draw_prize if self.overlay == "prize" else self.draw_gift)(dt)
            return
        if self.overlay == "chat":
            ui.shade(70)
            self.draw_chat()
            return
        if self.overlay == "emojis":
            ui.shade(40)
            ui.emotes.draw_picker()
            return
        ui.shade(150)
        if self.overlay == "dice":
            self.scene.draw_picker(dt)
            return
        if self.overlay == "records":
            self.draw_records()
            return
        if self.overlay == "update":
            self.draw_update()
            return
        if self.overlay == "invite":
            self.draw_invite()
            return
        if self.overlay == "months":
            self.scene.draw_months()
            return
        if self.overlay == "scoring" and getattr(self.scene, "draw_help", None):
            self.scene.draw_help()
            return
        if self.overlay == "scoring":
            lines = scoring_lines(self.scene.rules)
            h = 150 + 38 * len(lines)
            y = (H - h) / 2
            ui.box((390, y, 500, h), PAPER, 10)
            ui.text("Scoring", 422, y + 44, "handb", 28, INK)
            ui.text("in a single throw", 858, y + 48, "hand", 15, FADED, "midright")
            for i, (what, points) in enumerate(lines):
                cy = y + 96 + 38 * i
                ui.text(what, 422, cy, "ui", 19, INK)
                ui.text(points, 858, cy, "bold", 19, INK, "midright")
                ui.line(422, cy + 19, 858, cy + 19, (218, 209, 186))
            if ui.button((690, y + h - 58, 168, 42), "Back", size=17, ink=True,
                         key=(pygame.K_ESCAPE,) + BANK_KEYS):
                self.overlay = None
            return
        scene, cfg, wire = self.scene, self.settings, self.scene.wire
        items = [("Resume", "resume"), ("Records", "records"), (f"Sound: {'on' if cfg.sound else 'off'}", "sound"),
                 (f"Busts on pad: {BUSTS[cfg.busts]}", "busts"), ("Window" if self.full else "Full screen", "full")]
        dice = isinstance(scene, Table)
        if not dice:                            # that is about 10,000
            items = [item for item in items if item[1] != "busts"]
        if wire and wire.runs:
            items.append(("End game for everyone", "end"))
        items += [("Stop watching" if wire and wire.watching else "Leave game" if wire else "End game, change setup", "leave"), ("Quit", "quit")]
        h = 128 + 64 * len(items)
        y, chosen = (H - h) / 2, None
        ui.box((470, y, 340, h), PAPER, 10)
        ui.text("Menu" if wire else "Paused", 640, y + 46, "display", 30, INK, "center")
        for k, (label, what) in enumerate(items):
            first = k == 0
            if ui.button((506, y + 86 + 64 * k, 268, 52), label, primary=first, ink=not first, size=18,
                         key=(pygame.K_ESCAPE,) + BANK_KEYS if first else None):
                chosen = what
        ui.text("Space rolls, Enter banks, A best pick" if dice else scene.KEYS, 640, y + h - 22, "ui", 15, FADED, "center")
        if chosen == "resume":
            self.overlay = None
        elif chosen == "records":
            self.show_records("menu")
        elif chosen == "sound":
            cfg.sound = not cfg.sound
            cfg.save()
        elif chosen == "busts":
            styles = list(BUSTS)
            cfg.busts = styles[(styles.index(cfg.busts) + 1) % len(styles)]
            cfg.save()
        elif chosen == "full":
            self.toggle_full()
        elif chosen == "end":
            scene.end_for_all()
        elif chosen == "leave":
            scene.quit_game()
        elif chosen == "quit":
            self.running = False

    def draw_chat(self):
        """Who is here and what they say, over the score pad: in this game, or in the lobby."""
        ui, scene, wire = self.ui, self.scene, self.scene.wire
        line = wire or self.line
        x, y, w, h = PAD
        if not line:
            self.overlay = None
            return
        ui.box((x, y, w, h + 60), PAPER, 10)
        if not wire:
            self.in_hall = True
        elif not self.halls:
            self.in_hall = False
        if wire and self.halls:
            for k, (label, hall, new) in enumerate((("This game", False, line.unread), ("Lobby", True, line.hall_unread))):
                on = self.in_hall == hall
                if ui.button((x + 20 + 163 * k, y + 16, 157, 42), f"{label} ({new})" if new and not on else label, primary=on, ink=not on, size=17):
                    self.in_hall = hall
        else:
            ui.text("In this room" if wire else "In the lobby", x + 24, y + 38, "handb", 24, INK)
        line.read(self.in_hall)
        top = y + 82
        if self.in_hall:
            names = [p["name"] for p in line.people]
            text = "Online: " + ", ".join(names) if names else "Nobody else is online right now."
            for k, row in enumerate(ui.wrap(text, "ui", 17, w - 48)[:3]):
                ui.text(row, x + 24, top + 24 * k, "ui", 17, FADED)
            top += 24 * min(3, len(ui.wrap(text, "ui", 17, w - 48))) - 2
        else:
            top = self.draw_players(top)
        ui.line(x + 24, top, x + w - 24, top, PAPER_LINE, 2)
        bottom, lines = y + h - 62, line.hall_chat if self.in_hall else line.chat
        if lines:
            ui.chat(lines, x + 24, bottom, w - 48, bottom - top - 8, 18, INK, FADED, line.looks)
        else:
            ui.text("Nobody has said anything yet.", x + 24, top + 30, "ui", 17, FADED)
        scene.draft = ui.typing(getattr(scene, "draft", ""), 200)
        ui.field((x + 20, bottom + 10, w - 120, 46), scene.draft, True, "Say something")
        if (ui.button((x + w - 92, bottom + 11, 72, 44), "Send", bool(scene.draft.strip()), True, 17)
                or ui.take(ENTER_KEYS) and scene.draft.strip()):
            line.talk(scene.draft, self.in_hall)
            scene.draft = ""
        room = 54 if ui.emotes else 0
        if room and ui.emotes.button((x + 20, bottom + 66, 46, 44), "hall" if self.in_hall else "room"):
            return
        if ui.button((x + 20 + room, bottom + 66, w - 40 - room, 44), "Back to game", ink=True, size=17, key=(pygame.K_ESCAPE,)):
            self.overlay = None

    def draw_players(self, top):
        """Everyone in this game, and who is watching. Returns where that ends."""
        ui, scene, wire = self.ui, self.scene, self.scene.wire
        x, _, w, _ = PAD
        for i, (name, cpu, body, pips, here) in enumerate(wire.players):
            cy = top + 38 * i
            ui.face(x + 38, cy, 30, (body, pips, "") if cpu else wire.looks.get(name, (body, pips, "")))
            ui.text(name, x + 62, cy - 2, "handb", 18, INK)
            sure, may = scene.kick == i, wire.runs and here and not cpu and i != wire.you
            what = "computer" if cpu else "you" if i == wire.you else "" if here else "away"
            ui.text(what, x + w - (112 if sure else 70) if may else x + w - 24, cy, "ui", 16, FADED, "midright")
            if may and ui.button((x + w - (104 if sure else 62), cy - 17, 84 if sure else 42, 34),
                                 "Remove?" if sure else "×", size=16 if sure else 20, ink=True):
                if sure:
                    wire.say(t="kick", seat=i)
                scene.kick = None if sure else i
        top += 38 * len(wire.players)
        if wire.watchers:
            ui.text(ui.fit("Watching: " + ", ".join(wire.watchers), "ui", 16, w - 48), x + 24, top - 4, "ui", 16, FADED)
            top += 24
        return top - 10

    def draw_invite(self):
        ui, asked = self.ui, self.invite_text()
        if not asked:
            self.overlay = None
            return
        title, lines, ready = asked
        ui.box((390, 270, 500, 250), PAPER, 10)
        ui.text(ui.fit(title, "handb", 26, 440), 640, 324, "handb", 26, INK, "center")
        for i, line in enumerate(lines):
            ui.text(ui.fit(line, "ui", 18, 440), 640, 370 + 28 * i, "ui", 18, FADED, "center")
        if ui.button((420, 442, 270, 54), "Join", ready, True, 21):
            self.answer_invite(True)
        elif ui.button((702, 442, 158, 54), "Not now", ready, size=18, ink=True, key=(pygame.K_ESCAPE,)):
            self.answer_invite(False)

    def draw_update(self):
        ui, up = self.ui, self.updater
        version, _, size, _ = up.release
        loading = up.job and not up.problem
        ui.box((390, 210, 500, 380), PAPER, 10)
        ui.box((390, 210, 500, 12), (150, 48, 40), 3)
        ui.text("Update available", 426, 262, "handb", 30, INK)
        for i, (what, value) in enumerate((("New version", version), ("Your version", VERSION),
                                           ("Download", f"{size / 1e6:.0f} MB from GitHub"))):
            y = 320 + 40 * i
            ui.text(what, 426, y, "ui", 19, FADED)
            ui.text(value, 854, y, "bold", 19, INK, "midright")
            ui.line(426, y + 20, 854, y + 20, PAPER_LINE)
        if loading:
            share = up.got / size
            ui.box((426, 444, 428, 24), (222, 211, 184), 12)
            ui.box((426, 444, max(24, 428 * share), 24), BRASS, 12)
            ui.text(f"Downloading… {100 * share:.0f}%", 426, 492, "ui", 17, INK)
        elif up.problem:
            for i, line in enumerate(up.problem.split(". ", 1)):
                ui.text(line.rstrip(".") + ".", 426, 448 + 26 * i, "bold", 17, RED)
        else:
            ui.text("The game restarts when it is done.", 426, 448, "ui", 17, INK)
            ui.text("Your players, rules and records are kept.", 426, 474, "ui", 17, INK)
        # No keyboard shortcut: installing a program should take a deliberate click.
        if not loading and ui.button((426, 520, 230, 48), "Try again" if up.problem else "Update now",
                                     primary=True, size=19):
            up.download()
        elif ui.button((694, 520, 160, 48), "Cancel" if loading else "Not now", size=18, ink=True,
                       key=(pygame.K_ESCAPE,)):
            up.reset()
            self.overlay = None
        elif up.package:
            package = up.package
            up.reset()
            self.settings.save()
            up.problem = update.install(package)
            self.running = bool(up.problem)

    def show_records(self, back=None):
        self.overlay, self.back, self.sure = "records", back, False
        self.book = getattr(self.scene, "KEY", "dice")

    book = "dice"                       # whose records are shown

    def turn_page(self, r, size):
        """Buttons for the records of each game, side by side from r."""
        x, y, w, h = r
        for k, (game, (title, _)) in enumerate(PAGES.items()):
            on = self.book == game
            if self.ui.button((x + (w + 10) * k, y, w, h), title, primary=on, ink=not on, size=size) and not on:
                self.book, self.sure = game, False

    def draw_records(self):
        ui, book = self.ui, self.records
        ui.box((250, 74, 780, 652), PAPER, 10)
        ui.box((250, 74, 780, 12), (150, 48, 40), 3)
        ui.text("Records", 286, 124, "handb", 30, INK)
        self.turn_page((412, 102, 108, 42), 17)
        kinds = PAGES[self.book][1]
        for i, (kind, (title, _)) in enumerate(kinds.items()):
            y = 180 + 47 * i
            ui.line(286, y + 24, 994, y + 24, (218, 209, 186))
            ui.text(title, 286, y, "bold", 19, INK)
            best = book.best.get(kind)
            if not best:
                ui.text("not set yet", 706, y, "hand", 16, FADED)
                continue
            ui.text(shown(kind, best["value"]), 670, y, "handb", 23, INK, "midright")
            ui.text(ui.fit(best["name"], "handb", 18, 190), 706, y - 10, "handb", 18, INK)
            try:
                day = date.fromisoformat(best["date"])
                when = f"{day:%b} {day.day}, {day.year}"
            except ValueError:
                when = best["date"]
            ui.text(when, 994, y - 8, "ui", 14, FADED, "midright")
            ui.text(ui.fit(best["detail"], "ui", 14, 288), 706, y + 12, "ui", 14, FADED)
        ui.text("set by people, not computer players", 665, 682, "hand", 15, FADED, "center")
        if ui.button((286, 658, 210, 46), "Click again to clear" if self.sure else "Clear records",
                     any(k in book.best for k in kinds), size=17, ink=True):
            if self.sure:
                book.clear(kinds)
            self.sure = not self.sure
        if ui.button((834, 658, 160, 46), "Back", primary=True, key=(pygame.K_ESCAPE,) + ENTER_KEYS):
            self.overlay = self.back

    def toggle_full(self):
        self.full = not self.full
        if self.full:
            self.window = pygame.display.get_window_size()
            pygame.display.set_mode(pygame.display.get_desktop_sizes()[0], pygame.FULLSCREEN)
        else:
            pygame.display.set_mode(self.window, pygame.RESIZABLE)
        self.resized()

    def resized(self):
        self.ui.resize(pygame.display.get_surface())
        self._backdrops.clear()

    # -- main loop ---------------------------------------------------------------------
    def events(self):
        ui = self.ui
        ui.click, ui.keys, ui.typed, ui.hot = None, [], "", False
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                self.running = False
            elif e.type == pygame.VIDEORESIZE:
                self.resized()
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                ui.click = ui.page(e.pos)
            elif e.type == pygame.TEXTINPUT:
                ui.typed += e.text
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_F11:
                    self.toggle_full()
                else:
                    ui.keys.append(e.key)
        ui.mouse = ui.click or ui.page(pygame.mouse.get_pos())
        ui.held = pygame.mouse.get_pressed()[0]

    def frame(self, dt):
        self.keep_in_touch()
        ui, scene = self.ui, self.scene
        if self.intro:
            self.draw_intro(dt)
            self.draw_notice(dt)
            return
        emotes = ui.emotes
        emotes.update(dt)
        result = isinstance(scene, Playing) and scene.mode in ("over", "sudden")
        saved = ui.mouse, ui.click, ui.keys
        before = self.overlay           # a click that opens one is not also a click in it
        if self.overlay or result:      # the scene behind is only scenery
            ui.mouse, ui.click, ui.keys = (-1, -1), None, []
        elif isinstance(scene, Playing) and ui.take((pygame.K_ESCAPE,)):
            self.overlay = "menu"
        if not self.overlay or scene.wire:      # an online game cannot be paused
            scene.update(dt)
            if scene is not self.scene:         # that led to another screen
                ui.click, ui.keys, ui.typed = None, [], ""
                self.scene.draw()
                return
            result = result and scene.mode in ("over", "sudden")       # online the next round may just have begun
        if not (result and scene.podium):       # that fills the whole window
            scene.draw()
            if emotes and isinstance(scene, Playing) and not result:
                emotes.button(scene.EMOJI, "table")
        if result:
            if not self.overlay:
                ui.mouse, ui.click, ui.keys = saved
                saved = (-1, -1), None, []      # used up; not for an overlay it opens
            scene.draw_result(dt)
        if self.overlay and scene is self.scene:
            ui.mouse, ui.click, ui.keys = saved if self.overlay == before else ((-1, -1), None, [])
            self.draw_overlay(dt)
        # Ask once, before a game, and never in the middle of something.
        if (self.updater.release and not self.updater.asked and not self.overlay
                and isinstance(self.scene, (Home, Setup))):
            self.updater.asked = True
            self.scene.focus = None
            self.overlay = "update"
        self.offer_prize()
        self.offer_invite()
        if emotes:
            emotes.draw_large()
        self.draw_notice(dt)

    def run(self):
        clock = pygame.time.Clock()
        hand = False
        while self.running:
            dt = min(.05, clock.tick(60) / 1000)
            self.events()
            self.frame(dt)
            if self.ui.hot != hand:
                hand = self.ui.hot
                pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_HAND if hand else pygame.SYSTEM_CURSOR_ARROW)
            pygame.display.flip()
        self.close()
        self.settings.save()
        pygame.quit()


def main():
    update.clean_up()
    app = App()
    if update.FROZEN:                   # from source, git does the updating
        app.updater.check()
    app.run()
