"""Dominoes on the PC: the tiles, choosing what to play, and the table."""
import math
import random

import pygame

from . import domino as D
from . import domino_ai as ai
from .colors import Picker, contrast
from .domino_match import CLASSIC, DominoRules, Seen, number
from .rummy_table import FELT, PAD, PALE, RULE, TRAY, CardTable, RummySetup
from .show import Entry, Podium, Versus, ranked
from .ui import BRASS, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, PAPER_LINE, RED, SOFT, H

BOARD = (46, 110, 893, 432)                         # where the line is laid
SIZES = (36, 31, 26, 22, 19, 16, 14, 12)            # width of a tile there: the largest that fits
YARD = (52, 553)                                    # the boneyard, in a row at the bottom
HAND = (30, 712, 920)                               # my tiles: left, middle, width
SMALL, HELD, BIG = 17, 15, 50
GOLD = (206, 160, 84)
RIM = (30, 22, 20)                                  # around a picture on the back
SPOTS = {0: (), 1: ((1, 1),), 2: ((0, 0), (2, 2)), 3: ((0, 0), (1, 1), (2, 2)), 4: ((0, 0), (0, 2), (2, 0), (2, 2)),
         5: ((0, 0), (0, 2), (1, 1), (2, 0), (2, 2)), 6: ((0, 0), (0, 1), (0, 2), (2, 0), (2, 1), (2, 2))}
HELP = ("The highest double starts. Lay a tile so that the touching numbers match.",
        "Doubles lie across the line. If you can play, you have to.",
        "Block: if you cannot play, you knock and miss your turn.",
        "Draw: if you cannot play, take tiles from the boneyard until you can.",
        "Cross: like Draw, but the first double gets a tile on all four sides first.",
        "All Fives: when the open ends add up to a multiple of five, you score that.",
        "A double at an end counts in full. The first double can be played on all four",
        "sides: its last two open once the first two are taken, and count when played.",
        "Fives and Threes: multiples of three score as well.",
        "In both of those the last two tiles stay in the boneyard.",
        "Whoever plays their last tile wins the hand and scores the pips the others",
        "still hold. If nobody can play, the fewest pips win and score the difference;",
        "in a tie, the lightest single tile decides.",
        "In All Fives each difference is rounded to the nearest five.",
        "Partners sit across from each other and share their points.",
        "Muggins (house rule): call your points yourself, before the next tile is laid.",
        "After that anyone else can call them, and gets them.")
HELP_TEXT = []                                      # one text per rule, for a narrower page
for _line in HELP:
    if HELP_TEXT and not HELP_TEXT[-1].endswith("."):
        HELP_TEXT[-1] += " " + _line
    else:
        HELP_TEXT.append(_line)
LEVELS = (("easy", "Plays what fits, and often misses something better."),
          ("medium", "Looks for points, and keeps its own hand playable."),
          ("hard", "Remembers what you could not play, and blocks you."))
PARTNER = "partner"


def label(tile):
    a, b = D.TILES[tile]
    return f"double {('blank', 'one', 'two', 'three', 'four', 'five', 'six')[a]}" if a == b else f"{b}-{a}"


def about(cfg):
    """'All Fives to 100, partners, muggins'"""
    kind = D.KINDS[cfg["kind"]]
    return f"{kind.name} to {cfg['target']:,}" + (", partners" if cfg["partners"] else "") + (", muggins" if cfg["muggins"] and kind.fives else "")


def rules_of(settings):
    """The settings as rules for a game online, with my set of tiles."""
    cfg = settings.domino
    return DominoRules(cfg["kind"], cfg["target"], cfg["level"], cfg["partners"], cfg["muggins"], tuple(settings.tiles[2:]))


def about_rules(rules):
    """'All Fives to 100, partners, easy computers'"""
    return about({k: getattr(rules, k) for k in ("kind", "target", "partners", "muggins")}) + f", {rules.level} computers"


# ---- the tiles ----------------------------------------------------------------------------
def trim(body, back=False):
    """The color of the edge, and of the pin and the pattern."""
    edge = [int(c * (.55 if back else .78)) for c in body]
    if max(body) < 70:                              # a dark tile needs a lighter edge to be seen
        edge = [c + 50 for c in body]
    return edge, GOLD if contrast(GOLD, body) > 1.7 else (48, 34, 20)


class Bones:
    """Pictures of the tiles, upright, with the lower number at the top."""
    def __init__(self, ui, paint=CLASSIC, back=""):
        self.ui, self.made, self.paint, self.back = ui, {}, paint, back         # back: the picture on the back, if there is one

    def get(self, tile, width, turn=0):
        """tile None is the back. width in pixels, turn in degrees against the clock."""
        paint = tuple(map(tuple, self.paint))
        art = self.ui.skins.get(self.back) if tile is None and self.back else None
        if art:
            paint = paint, art
        key = tile, width, round(turn) % 360, paint
        if key not in self.made:
            if len(self.made) > 700:
                self.made.clear()
            up = self.made.get((tile, width, 0, paint)) or self.make(tile, width, *(paint[0] if art else paint), art)
            self.made[(tile, width, 0, paint)] = up
            self.made[key] = up if not key[2] else pygame.transform.rotate(up, key[2]) if key[2] % 90 == 0 else pygame.transform.rotozoom(up, key[2], 1)
        return self.made[key]

    @staticmethod
    def make(tile, w, ivory, pip, back, art=None):
        k = 6 if w < 30 else 4
        W = w * k
        s = pygame.Surface((W, 2 * W), pygame.SRCALPHA)
        r, body = W // 6, back if tile is None else ivory
        edge, gold = trim(body, tile is None)
        if tile is None and art:                    # a picture that fills it, inside a thin dark rim
            e = max(k // 2, W // 22)
            s.fill((255, 255, 255, 0))
            pygame.draw.rect(s, (255, 255, 255), (e, e, W - 2 * e, 2 * W - 2 * e), border_radius=r - e // 2)
            s.blit(pygame.transform.smoothscale(art.convert_alpha(), (W, 2 * W)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            whole = pygame.Surface((W, 2 * W), pygame.SRCALPHA)
            whole.fill((*RIM, 0))
            pygame.draw.rect(whole, RIM, (0, 0, W, 2 * W), border_radius=r)
            whole.blit(s, (0, 0))
            return pygame.transform.smoothscale(whole, (w, 2 * w))
        s.fill((*edge, 0))
        pygame.draw.rect(s, edge, (0, 0, W, 2 * W), border_radius=r)
        e = max(k // 2, W // 22)
        pygame.draw.rect(s, body, (e, e // 2, W - 2 * e, 2 * W - 2 * e), border_radius=r - e // 2)
        if tile is None:
            for m, color in ((W // 7, gold), (W // 7 + max(k // 2, W // 34), body)):
                pygame.draw.rect(s, color, (m, m, W - 2 * m, 2 * W - 2 * m), border_radius=r // 2)
            c, d = W, W // 5
            pygame.draw.polygon(s, gold, [(W // 2, c - 2 * d), (W // 2 + d, c), (W // 2, c + 2 * d), (W // 2 - d, c)])
        else:
            pygame.draw.line(s, [(a + b) // 2 for a, b in zip(body, pip)], (W * .14, W), (W * .86, W), max(k // 2, W // 28))
            pygame.draw.circle(s, gold, (W // 2, W), W // 13)
            for half, n in enumerate(D.TILES[tile]):
                for i, j in SPOTS[n]:
                    at = W * (.25 + .25 * i), W * (half + .25 + .25 * j)
                    pygame.draw.circle(s, pip, at, W * (.095 if w > 20 else .11))
        return pygame.transform.smoothscale(s, (w, 2 * w))

    def draw(self, tile, x, y, width, turn=0, face=1.0, alpha=255, shadow=True):
        """With its middle at x, y. face below a half shows the back; in between it is turning over."""
        ui = self.ui
        img = self.get(tile if face > .5 else None, ui.px(width), turn)
        if 0 < face < 1:
            img = pygame.transform.smoothscale(img, (max(2, round(img.get_width() * abs(2 * face - 1))), img.get_height()))
        px, py = ui.pt(x, y)
        if shadow:
            r, d = img.get_rect(center=(px, py)), max(1, ui.px(width * .07))
            dark = self.dark(r.size, round(turn) % 90 == 0)
            if dark:
                ui.screen.blit(dark, (r.x + d, r.y + d))
        img.set_alpha(alpha)
        ui.screen.blit(img, img.get_rect(center=(round(px), round(py))))

    def dark(self, size, straight):
        if not straight:
            return None
        key = "dark", size
        if key not in self.made:
            s = pygame.Surface(size, pygame.SRCALPHA)
            pygame.draw.rect(s, (4, 18, 18, 110), s.get_rect(), border_radius=min(size) // 6)
            self.made[key] = s
        return self.made[key]


class Bone:
    """A tile on its way to where it belongs."""
    def __init__(self, x, y, w):
        self.x, self.y, self.w, self.turn, self.face, self.delay = x, y, w, 0.0, 0.0, 0.0
        self.goal = x, y, w, 0, 0

    def update(self, dt):
        if self.delay > 0:
            self.delay -= dt
            return
        x, y, w, turn, face = self.goal
        k = 1 - math.exp(-dt * 10)
        self.x, self.y, self.w = self.x + (x - self.x) * k, self.y + (y - self.y) * k, self.w + (w - self.w) * k
        way = (turn - self.turn + 180) % 360 - 180          # the short way round
        self.turn = turn if abs(way) < 2 else self.turn + way * k
        self.face += max(-dt * 5, min(dt * 5, face - self.face))

    def arrive(self):
        self.x, self.y, self.w, self.turn, self.face = self.goal
        self.delay = 0

    @property
    def moving(self):
        return abs(self.x - self.goal[0]) + abs(self.y - self.goal[1]) > 3


# ---- laying the line ----------------------------------------------------------------------
def angle(tile, way, outer):
    """How far the upright tile is turned when its outer number points the way it goes."""
    if D.is_double(tile):
        return 90 if way[1] else 0
    down = {(0, 1): 0, (1, 0): 90, (0, -1): 180, (-1, 0): 270}[way]
    return down if outer == D.TILES[tile][1] else (down + 180) % 360


def walk(pieces, start, way, side, low, high, long):
    """Lay an arm: straight on up to the edge, then round the corner to the given side and back again.
    low, high: how far it may go along its way. Returns [(tile, x, y, turn, half width, half height)]."""
    (x, y), found, corner, lane, run = start, [], None, True, 0
    ahead = way
    for tile, _, outer in pieces:
        double = D.is_double(tile)
        if lane:
            at = x * way[0] + y * way[1]            # along the first way
            room = high - at if ahead == way else at - low
            if corner and room < (3 if double else 2):
                (x, y), back = (corner[0] + side[0] / 2, corner[1] + side[1] / 2), (-ahead[0], -ahead[1])
                ahead, lane, run = side, False, 0
        elif corner and run >= long:
            ahead, lane = back, True
            x, y = corner[0] + ahead[0] / 2, corner[1] + ahead[1] / 2
        n = 1 if double else 2
        cx, cy = x + ahead[0] * n / 2, y + ahead[1] * n / 2
        flat = bool(ahead[0]) != double
        found.append((tile, cx, cy, angle(tile, ahead, outer), 1 if flat else .5, .5 if flat else 1))
        x, y, run = x + ahead[0] * n, y + ahead[1] * n, run + n
        corner = None if double else (x - ahead[0] / 2, y - ahead[1] / 2)
    return found


def lay(line, up, down, middle, four, area, sizes=SIZES):
    """Where every tile goes, for the largest size that fits: (size, {tile: (x, y, turn)}), from the middle of the area.
    middle: the place in the line that lies there. four: the arms keep to a quarter each instead of a half."""
    tile, _, right = line[middle]
    double = D.is_double(tile)
    arms = (([[t, a, b] for t, a, b in line[middle + 1:]], (1, 0), (0, 1)),
            ([[t, b, a] for t, a, b in reversed(line[:middle])], (-1, 0), (0, -1)),
            (up, (0, -1), (1, 0)), (down, (0, 1), (-1, 0)))
    tried = None
    for size in sizes:
        w, h = area[0] / size / 2 - .15, area[1] / size / 2 - .15
        for long in (4, 2):
            found = [(tile, 0, 0, angle(tile, (1, 0), right), .5 if double else 1, 1 if double else .5)]
            for pieces, way, side in arms:
                reach = (.5 if double else 1) if way[0] else 1
                high = w if way[0] else h
                found += walk(pieces, (way[0] * reach, way[1] * reach), way, side, 1.7 if four or way[1] else -w, high, long)
            tried = size, {t: (x * size, y * size, turn) for t, x, y, turn, *_ in found}
            if fits(found, w, h):
                return tried
    return tried


def fits(found, w, h):
    for i, (_, x, y, _, a, b) in enumerate(found):
        if abs(x) + a > w + .01 or abs(y) + b > h + .01:
            return False
        for _, x2, y2, _, a2, b2 in found[:i]:
            if abs(x - x2) < a + a2 - .01 and abs(y - y2) < b + b2 - .01:
                return False
    return True


# ---- before the game ----------------------------------------------------------------------
class DominoOptions:
    """Which game, what to play to, the computers and the house rules, on the right page."""
    typed = None                                    # the target while it is being typed
    affordable = True

    @property
    def cfg(self):
        return self.app.settings.domino

    @property
    def four(self):
        """Whether there can be partners."""
        return 4 in D.KINDS[self.cfg["kind"]].tiles

    def set_target(self, points):
        self.cfg["target"] = max(10, min(10_000, points))

    def draw_options(self):
        ui, cfg = self.ui, self.cfg
        ui.text("Game", 680, 206, "display", 26)
        ui.line(680, 230, 1180, 230, RULE, 2)
        for k, (key, kind) in enumerate(D.KINDS.items()):
            r = (680 + 169 * k, 242, 158, 42) if k < 3 else (680 + 253 * (k - 3), 290, 242, 42)
            if ui.button(r, kind.name, primary=cfg["kind"] == key, size=18):
                cfg["kind"] = key
        kind = D.KINDS[cfg["kind"]]
        ui.text(kind.line, 680, 350, "ui", 17, PALE)
        ui.text("Play to", 680, 388, "display", 26)
        if self.typed is not None:
            self.typed = "".join(ch for ch in ui.typing(self.typed, 6) if ch.isdigit())
        hit = ui.field((680, 412, 100, 44), f"{cfg['target']}" if self.typed is None else self.typed, self.typed is not None)
        done = self.typed is not None and (ui.take((pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB)) or ui.click and not hit)
        if done:
            if self.typed:
                self.set_target(int(self.typed))
            self.typed = None
        elif hit:
            self.typed = ""
        for k, points in enumerate((50, 100, 150, 250)):
            if ui.button((794 + 98 * k, 412, 90, 44), f"{points:,}", primary=cfg["target"] == points, size=18):
                self.set_target(points)
                self.typed = None
        ui.text("Computer players", 680, 492, "display", 26)
        for k, (level, line) in enumerate(LEVELS):
            if ui.button((680 + 169 * k, 516, 158, 44), ai.LEVELS[level].name, primary=cfg["level"] == level, size=18):
                cfg["level"] = level
            if cfg["level"] == level:
                ui.text(line, 680, 578, "ui", 17, PALE)
        four = self.four
        ui.text("Partners", 680, 614, "display", 22, alpha=255 if four else 120)
        ui.text("Two against two." if four else "For four players.", 790, 615, "ui", 16, PALE)
        cfg["partners"] = ui.toggle(1126, 614, cfg["partners"], four)
        ui.text("Muggins", 680, 652, "display", 22, alpha=255 if kind.fives else 120)
        ui.text("Forget to call your points, and others may." if kind.fives else "For All Fives, and Fives and Threes.", 790, 653, "ui", 16, PALE)
        cfg["muggins"] = ui.toggle(1126, 652, cfg["muggins"], kind.fives)


class DominoSetup(DominoOptions, Picker, RummySetup):
    KEY, TITLE = "domino", "Dominoes"
    LINE = "Match the ends, watch what the others cannot play, and get rid of your tiles."
    PAINT = (2, "Tiles"), (3, "Pips"), (4, "Backs")
    CLASSIC, painting = CLASSIC, "Your dominoes"

    @property
    def most(self):
        return max(D.KINDS[self.cfg["kind"]].tiles)

    @property
    def four(self):
        return len(self.players) == 4

    @property
    def players(self):
        return super().players[:self.most]

    def role(self, i):
        if i == 0:
            return "you"
        return "your partner" if i == 2 and self.cfg["partners"] and len(self.players) == 4 else "computer"

    # -- the colors of my set --
    @property
    def painted(self):
        return self.app.settings.tiles

    def show_bones(self, *tiles):
        """[(tile or None for a back, x, y, width, turn)]"""
        for tile, x, y, w, turn in tiles:
            self.ui.bone(tile, self.painted[2:], x, y, w, turn, 255, True, self.app.settings.top)

    def show_painted(self, player):
        sway = 5 * math.sin(self.turn * 1.4)
        self.show_bones((None, 500, 330, 72, -14 - sway), (D.TILES.index((5, 6)), 396, 372, 84, 8 + sway))

    def choose_top(self, r, size):
        """A button for the picture on the backs, once there is one to choose."""
        cfg = self.app.settings
        if cfg.tops and self.ui.button(r, f"Back: {cfg.top_name}", size=size, ink=True):
            cfg.next_top()
            if self.app.line:
                self.app.line.look(*cfg.look)

    def more_paint(self, player):
        self.choose_top((322, 548, 244, 42), 18)

    def draw_mine(self, y):
        self.show_bones((27, 530, y, 21, 0), (None, 555, y, 21, 0))
        if self.ui.button((340, y - 21, 160, 42), "Colors", size=16, ink=True):
            self.show_part(2)
            self.app.overlay = "dice"
        return True

    def table(self, players):
        cfg = self.cfg
        return DominoTable(self.app, players, cfg["target"], cfg["kind"], cfg["level"], cfg["partners"], cfg["muggins"])

    def draw_help(self):
        draw_help(self.app)


def draw_help(app):
    ui, h = app.ui, 150 + 32 * len(HELP)
    y = (H - h) / 2
    ui.box((312, y, 656, h), PAPER, 10)
    ui.text("Dominoes", 352, y + 44, "handb", 28, INK)
    for i, line in enumerate(HELP):
        ui.text(line, 352, y + 92 + 32 * i, "ui", 18, INK)
    if ui.button((760, y + h - 58, 168, 42), "Back", size=17, ink=True, key=(pygame.K_ESCAPE, pygame.K_RETURN)):
        app.overlay = None


# ---- the table ----------------------------------------------------------------------------
class DominoTable(CardTable):
    KEY = "domino"
    KEYS = "Space draws, knocks or plays, C counts your points"
    LAST = "Last hand"
    MIX = 2.2                                       # seconds the tiles are shuffled
    BONES = Bones
    BOARD, SIZES, YARD, HAND = BOARD, SIZES, YARD, HAND
    HELD, SMALL, BIG, SHUFFLED, DOWN = HELD, SMALL, BIG, 30, 42     # widths of tiles; how far down a plate they stand
    NEAR = 0                                        # how close to its place one always may click

    def __init__(self, app, names, target=100, kind="draw", level="easy", partners=False, muggins=False, rng=None):
        self.app, self.ui, self.sounds = app, app.ui, app.sounds
        pygame.key.set_repeat()
        self.rng = rng or random.Random()
        self.game = D.Dominoes(names, target, kind, partners, muggins, self.rng)
        self.level, self.bones = ai.LEVELS[level], self.BONES(self.ui, app.settings.tiles[2:], app.settings.top)
        self.people, self.bots = [self.ME], len(names) > 1
        self.broken = 0                             # records of the whole game
        self.new_hand()

    @classmethod
    def online(cls, app, wire):
        """The table of the room we are in, from what the server just said about it. The set is that of whoever opened it."""
        t = cls.__new__(cls)
        t.app, t.ui, t.sounds, t.wire, t.ME = app, app.ui, app.sounds, wire, wire.you
        pygame.key.set_repeat()
        t.rng, t.level, t.bones, t.broken = random.Random(), ai.LEVELS[wire.rules.level], cls.BONES(t.ui, wire.rules.colors, wire.bone), 0
        t.people = [] if wire.watching else [i for i, p in enumerate(wire.players) if not p[1]]     # nothing for my record book if I only watch
        t.bots = any(p[1] for p in wire.players)
        t.game = Seen([p[0] for p in wire.players], wire.rules, None if wire.watching else wire.you)
        t.game.take_in(wire.view, fresh=True)
        t.new_hand()
        if wire.step:                               # it was under way already
            t.age, t.wait, t.dealing, t.news = 9.0, 0, [], []
            t.place()
            for bone in t.sprites.values():
                bone.arrive()
            if t.game.phase == D.OVER:
                t.mode = "over"
        return t

    def new_hand(self):
        game = self.game
        self.mode, self.picked, self.drag = "play", None, None      # the tile I picked, and where I hold it
        self.news, self.toast, self.callers, self.floats, self.did = [], None, [], [], {}
        self.key = self.where = None                # the line as it was laid last, and where it went
        x, y, w, h = self.BOARD
        mid, spread = (x + w / 2, y + h / 2 + 10), random.Random(self.rng.random())
        self.heap = [(spread.uniform(.25, 1), spread.uniform(0, 2 * math.pi), spread.uniform(-1.6, 1.6)) for _ in range(28)]
        self.sprites = {t: Bone(*mid, self.SHUFFLED) for t in (*range(28), *game.yard, *(t for hand in game.hands for t in hand))}
        self.age = 0.0
        self.shake()
        for bone in self.sprites.values():
            bone.arrive()
        hands = [game.hands[(game.starter + k) % len(game.names)] for k in range(len(game.names))]
        order = [hand[i] for i in range(max(map(len, hands))) for hand in hands if i < len(hand)]
        for k, tile in enumerate([*order, *game.yard]):
            self.sprites[tile].delay = self.MIX + .05 * k
        self.wait = self.MIX + .05 * 28 + .7
        self.dealing = [self.MIX + .05 * k for k in range(len(order))]
        self.tell(f"{self.name(game.starter)} {'start' if game.starter == self.ME else 'starts'} with the {label(game.opener)}."
                  if not game.rules.fives else f"{self.name(game.starter)} {'have' if game.starter == self.ME else 'has'} the highest double.")

    def shake(self):
        """The tiles face down, going round under a flat hand."""
        x, y, w, h = self.BOARD
        game = self.game
        for tile, (r, a, spin) in zip((*game.yard, *(t for hand in game.hands for t in hand)), self.heap):
            bone = self.sprites[tile]
            if bone.delay > 0 or not self.age:
                a += self.age * 2.6 * (1.4 - r) * min(1, max(0, self.MIX - self.age) * 2 + .1)
                bone.x, bone.y = x + w / 2 + math.cos(a) * r * w * .28, y + h / 2 + 10 + math.sin(a) * r * h * .35
                bone.turn, bone.w, bone.face = math.degrees(spin * (1 + min(self.age, self.MIX))), self.SHUFFLED, 0

    # -- little helpers --
    @property
    def mine(self):
        return (self.game.phase == D.PLAY and self.game.current == self.ME and self.wait <= 0 and self.mode == "play"
                and (not self.wire or self.wire.on and self.asked <= 0))

    @property
    def mates(self):
        """Me, and my partner if I have one."""
        return self.game.side(self.ME) if self.ME >= 0 else []

    def side_name(self, p):
        """Whoever shares the points of p."""
        side = self.game.side(p)
        return " and ".join(self.name(k) for k in sorted(side, key=lambda k: k != self.ME))

    def float(self, text, x, y, color=BRASS):
        self.floats.append([text, x, y, 0.0, color])

    def seat(self, p):
        """The middle of a player's place."""
        if p == self.ME:
            return self.HAND[0] + self.HAND[2] / 2, 600
        x, y, w, h = self.plates()[p]
        return x + w / 2, y + h / 2

    emote_at = seat

    # -- moves, by anyone --
    # Each does something in the game and then tells about it. Online the server does the
    # first and tells every device, which then only does the second.
    def act_play(self, tile, side):
        if self.wire:
            self.ask("play", tile=tile, side=side)
            return True
        game, who = self.game, self.game.current
        points = game.play(tile, side)
        if points is None:
            return False
        self.callers = []
        if game.muggins and game.phase == D.PLAY:
            if game.called and who != self.ME and self.rng.random() < self.level.honest:
                self.callers.append([self.rng.uniform(.5, 1.0), who])
            if game.missed:
                self.callers += [[self.rng.uniform(*self.level.calls), k] for k in range(len(game.names))
                                 if k != self.ME and k not in game.side(game.missed[0]) and self.rng.random() < self.level.notice]
        self.played(who, tile, points)
        return True

    def played(self, who, tile, points):
        game = self.game
        self.picked, self.did[who] = None, ""
        self.sounds.clack(.9 if D.is_double(tile) else .6)
        self.tell(f"{self.name(who)} played the {label(tile)}.")
        self.place()
        if points and not game.muggins:
            self.scored(who, points)
        self.wait = (2.6 if who == self.ME else 2.0) if game.muggins else 1.15 if points else .8
        if game.phase == D.OVER:
            self.ended()

    def scored(self, who, points):
        self.float(f"+{points}", *self.sprites[self.game.last].goal[:2])
        self.sounds.play("bank")
        self.tell(f"{self.name(who)} scored {points}.")
        self.record("d_play", points, who, f"with the {label(self.game.last)}")

    counting = False                                # I have asked the server for points

    def act_call(self, p):
        """Someone calls points."""
        if self.wire:
            if self.wire.on:
                self.counting = True
                self.wire.play("call")
            return
        found = self.game.call(p)
        if found:
            self.counted(p, *found)
        elif p == self.ME:
            self.nothing()

    def nothing(self):
        self.say("There is nothing to count for you.", 1.6)

    def counted(self, p, whose, points):
        game = self.game
        if whose == p:
            self.scored(p, points)
        else:
            self.say(f"Muggins! {self.name(p)} {'take' if p == self.ME else 'takes'} the {points} points {'you' if whose == self.ME else game.names[whose]} forgot.", 3)
            self.tell(f"{self.name(p)} called muggins: {points}.")
            self.float(f"+{points}", *self.seat(p))
            self.sounds.play("ring", .7)
            self.callers = []
        if game.phase == D.OVER:
            self.ended()

    def act_draw(self, i=None):
        if self.wire:
            self.ask("draw", i=i)
            return
        who = self.game.current
        if self.game.draw(i) is not None:
            self.drew(who)

    def drew(self, who):
        self.sounds.play("pick")
        self.did[who] = "draws"
        self.tell(f"{self.name(who)} drew a tile.")
        self.wait = .35 if who == self.ME else .6

    def act_knock(self):
        if self.wire:
            self.ask("knock")
            return
        who = self.game.current
        if self.game.knock():
            self.knocked(who)

    def knocked(self, who):
        self.sounds.play("knock")
        self.did[who] = "knocks"
        self.float("knock knock", *self.seat(who), CREAM)
        self.tell(f"{self.name(who)} {'knock' if who == self.ME else 'knocks'}.")
        self.wait = 1.0
        if self.game.phase == D.OVER:
            self.ended()

    # -- online --
    def follow(self, event, view):
        """Someone did something. The view says how things stand after it."""
        do, who, game = event["do"], event["who"], self.game
        fresh = do == "next"
        was = game.take_in(view, event, fresh)
        if do != "call" or who == self.ME:
            self.asked, self.counting = 0, False
        if fresh:
            self.new_hand()
            return
        for tile, before in was.items():            # turned over: it goes on from where it was
            self.sprites[tile] = self.sprites.pop(before, None) or self.sprites[tile]
        for tile in (*game.yard, *(t for hand in game.hands for t in hand)):
            self.sprites.setdefault(tile, Bone(self.YARD[0], self.YARD[1] + self.SMALL, self.SMALL))
        if do == "play":
            self.played(who, event["tile"], int(event["points"]))
        elif do == "draw":
            self.drew(who)
        elif do == "knock":
            self.knocked(who)
        elif do == "call":
            self.counted(who, number(event["whose"], len(game.names)), int(event["points"]))

    def refused(self):
        if self.counting:
            self.counting = False
            self.nothing()

    def ended(self):
        """The hand is over: keep the records."""
        game = self.game
        self.wait, self.picked, self.callers = 2.0, None, []
        who = game.best
        if game.blocked:
            self.say("Nobody can play. The fewest pips win.", 2.4)
        elif game.out is not None:
            self.say(f"Domino! {self.name(who)} {'are' if who == self.ME else 'is'} out.", 2.4)
            self.sounds.play("slam", .4)
        for p, scores in enumerate(game.rounds[-1]):
            if sum(scores):
                self.record("d_hand", sum(scores), p, f"{game.rules.name}, hand {len(game.rounds)}")
        if game.winners:
            self.score_win()

    def score_win(self):
        game, me = self.game, self.ME
        if me not in game.winners:
            return
        total, second = game.totals[me], max(game.totals[p] for p in range(len(game.names)) if p not in game.winners)
        rest = f"{game.rules.name} to {game.target:,}" + (", partners" if game.partners else "")
        self.record("d_margin", total - second, me, rest)
        self.record("d_close", total - second, me, rest)
        self.record("d_quick", len(game.rounds), me, rest)
        if self.bots:
            if not self.wire:                       # online the server notices
                self.app.beat("domino", self.level.name.lower())
            self.record("d_level", list(ai.LEVELS.values()).index(self.level) + 1, me, rest)

    # -- time --
    def think(self):
        game = self.game
        move = ai.choose(game, self.rng, self.level)
        if move:
            self.act_play(*move)
        elif game.can_draw:
            self.act_draw()
        else:
            self.act_knock()

    def update(self, dt):
        if self.wire:
            self.asked = max(0, self.asked - dt)
            self.listen()
            if self.app.scene is not self:
                return
        if not self.age:                            # not before: the players may still be introduced
            self.sounds.play("bones")
        self.age += dt
        if self.age < self.MIX + 1.6:
            self.shake()
        while self.dealing and self.dealing[0] <= self.age:
            self.dealing.pop(0)
            if len(self.dealing) % 2:
                self.sounds.clack(.15)
        for bone in self.sprites.values():
            bone.update(dt)
        for f in self.floats:
            f[3] += dt
        self.floats = [f for f in self.floats if f[3] < 1.7]
        if self.toast:
            self.toast[1] -= dt
            if self.toast[1] <= 0:
                self.toast = None
        if self.mode != "play":
            return
        self.wait -= dt
        for caller in self.callers:
            caller[0] -= dt
        due = [c for c in self.callers if c[0] <= 0]
        if due:
            self.callers.remove(due[0])
            if self.game.phase == D.PLAY:
                self.act_call(due[0][1])
        if self.wait > 0:
            return
        if self.game.phase == D.OVER:
            self.mode = "over"
            if not self.game.winners:
                self.sounds.play("bank")
        elif self.game.current != self.ME and not self.wire:
            self.think()

    # -- where everything goes --
    def plates(self):
        """player -> their place at the top of the felt."""
        n, me = len(self.game.names), self.ME
        others = n - (me >= 0)
        w = (FELT[2] - 14) / others
        return {(me + 1 + k) % n: (FELT[0] + 7 + w * k + 3, FELT[1] + 6, w - 6, 62) for k in range(others)}

    def laid(self, tile=None, side=None):
        """(size, {tile: (x, y, turn)}) for the line, with one more tile if one is given."""
        g = self.game
        keep = g.line, g.up, g.down, g.root, g.spinner
        if tile is not None:
            g.line, g.up, g.down = list(g.line), list(g.up), list(g.down)
            g.put(tile, side)
        line, up, down, four = g.line, g.up, g.down, g.spinner is not None
        middle = g.at(g.spinner) if four else g.root
        g.line, g.up, g.down, g.root, g.spinner = keep
        if not line:
            return self.SIZES[0], {}
        left, top, w, h = self.BOARD
        x, y = left + w / 2, top + h / 2
        if h > w:                                   # a tall table: the line runs down instead of to the right
            size, found = lay(line, up, down, middle, four, (h, w), self.SIZES)
            return size, {t: (x - b, y + a, (turn - 90) % 360) for t, (a, b, turn) in found.items()}
        size, found = lay(line, up, down, middle, four, (w, h), self.SIZES)
        return size, {t: (x + a, y + b, turn) for t, (a, b, turn) in found.items()}

    @property
    def table(self):
        """The line as it lies now; it is only worked out when it has changed."""
        g = self.game
        key = len(g.line), len(g.up), len(g.down), g.last
        if key != self.key:
            self.key, self.where = key, self.laid()
        return self.where

    def targets(self):
        """[(side, x, y, turn, size)] where the tile I picked could go."""
        if self.picked is None or not self.mine:
            return []
        found = []
        for side in self.game.places(self.picked):
            size, where = self.laid(self.picked, side)
            found.append((side, *where[self.picked], size))
        return found

    def hand_spots(self):
        """[(tile, x, y, width)] of mine, with their middle."""
        hand = sorted(self.game.hands[self.ME], key=lambda t: D.TILES[t]) if self.ME >= 0 else []
        step = min(self.BIG + 12, self.HAND[2] / max(1, len(hand)))
        w = min(self.BIG, step * .92)
        x = self.HAND[0] + self.HAND[2] / 2 - step * (len(hand) - 1) / 2
        return [(t, x + step * i, self.HAND[1] - (12 if t == self.picked else 0), w) for i, t in enumerate(hand)]

    def yard_spots(self):
        step = 26
        return [(t, self.YARD[0] + self.SMALL / 2 + step * i, self.YARD[1] + self.SMALL, self.SMALL) for i, t in enumerate(self.game.yard)]

    def place(self):
        """Give every tile its goal."""
        game, over = self.game, self.game.phase == D.OVER
        for t, x, y, w in self.yard_spots():
            self.sprites[t].goal = x, y, w, 0, 0
        for p, (x, y, w, h) in self.plates().items():
            hand = sorted(game.hands[p]) if over else game.hands[p]
            step = min(self.HELD + 4, (w - 24) / max(1, len(hand)))
            for i, t in enumerate(hand):
                self.sprites[t].goal = x + 12 + self.HELD / 2 + step * i, y + self.DOWN, self.HELD, 0, int(over)
        for t, x, y, w in self.hand_spots():
            self.sprites[t].goal = x, y, w, 0, 1
        size, where = self.table
        for t, (x, y, turn) in where.items():
            self.sprites[t].goal = x, y, size, turn, 1

    # -- painting --
    def backdrop(self):
        app = self.app
        if "domino" not in app._backdrops:
            ui, real = self.ui, self.ui.screen
            page = app.wood_page()
            ui.screen = page
            app.tray(TRAY, FELT)
            app.paper(PAD)
            ui.screen = real
            app._backdrops["domino"] = page
        return app._backdrops["domino"]

    def paint(self, tile, alpha=255):
        b = self.sprites[tile]
        self.bones.draw(tile, b.x, b.y, b.w, b.turn, b.face, alpha)

    def draw(self):
        ui, game = self.ui, self.game
        ui.screen.blit(self.backdrop(), (0, 0))
        self.place()
        for p, r in self.plates().items():
            now = p == game.current and game.phase == D.PLAY and self.mode == "play"
            ui.box(r, FELT_DARK, 10, BRASS if now else (12, 46, 45), 2, 200)
            mate = p in self.mates
            note = f"{self.did.get(p) or ('your partner' if mate else '')}"
            name = ui.fit(game.names[p], "bold", 16, r[2] - 60)
            ui.text(name, r[0] + 12, r[1] + 14, "bold", 16, BRASS if now else CREAM)
            if note:
                ui.text(ui.fit(note, "ui", 14, r[2] - 40 - ui.width(name, "bold", 16)), r[0] + 20 + ui.width(name, "bold", 16), r[1] + 15, "ui", 14, PALE)
            ui.text(f"{len(game.hands[p])}", r[0] + r[2] - 12, r[1] + 14, "bold", 16, PALE, "midright")
        if game.yard and self.age > self.MIX:
            x = self.YARD[0] + 26 * len(game.yard) + 10
            left = len(game.yard) - game.rules.leave
            ui.text("sleeping" if not game.rules.draws else "boneyard" if left > 0 else "the last two stay", x, self.YARD[1] + self.SMALL, "ui", 15, PALE)
        if game.rules.fives and not game.muggins and game.line:
            ui.text(f"The ends add up to {game.count}", FELT[0] + FELT[2] - 18, self.YARD[1] + self.SMALL, "bold", 17, BRASS if game.points_for(game.count) else PALE, "midright")
        self.draw_tiles()
        self.draw_pad()
        for text, x, y, age, color in self.floats:
            ui.text(text, x + 2, y - 26 - 34 * age + 2, "display", 34, DARK, "center", int(255 * min(1, (1.7 - age) * 2)))
            ui.text(text, x, y - 26 - 34 * age, "display", 34, color, "center", int(255 * min(1, (1.7 - age) * 2)))
        self.draw_controls()

    def draw_tiles(self):
        ui, game = self.ui, self.game
        targets = self.targets()
        near = self.nearest(targets)
        for side, x, y, turn, size in targets:
            a, b = (size, size / 2) if round(turn) % 180 else (size / 2, size)
            hot = near and near[0] == side
            ui.box((x - a - 3, y - b - 3, 2 * a + 6, 2 * b + 6), BRASS, 7, (255, 226, 160) if hot else BRASS, 3, 230 if hot else 120)
            if hot or len(targets) == 1:
                self.bones.draw(self.picked, x, y, size, turn, 1, 190, False)
        on = self.table[1]
        mine, free = game.hands[self.ME] if self.ME >= 0 else [], {t for t, _ in game.moves()} if self.mine else None
        rest = []
        for t in (*game.yard, *(t for h in game.hands for t in h), *on):
            bone = self.sprites[t]
            if bone.moving or bone.delay > 0 or t == self.drag:
                rest.append(t)
                continue
            if t == game.last and self.mode == "play":
                w = bone.w
                a, b = (w, w / 2) if round(bone.turn) % 180 else (w / 2, w)
                ui.box((bone.x - a - 2, bone.y - b - 2, 2 * a + 4, 2 * b + 4), BRASS, 6)
            self.paint(t, 120 if free is not None and t in mine and t not in free else 255)
        for t in rest:
            self.paint(t)

    def nearest(self, targets):
        """The place a click or a dragged tile means."""
        x, y = self.ui.mouse
        best = min(targets, key=lambda t: math.hypot(t[1] - x, t[2] - y), default=None)
        return best if best and math.hypot(best[1] - x, best[2] - y) < (90 if self.drag is not None else max(self.NEAR, 1.1 * best[4])) else None

    def draw_pad(self):
        ui, game = self.ui, self.game
        x, y, w, h = PAD
        ui.text(game.rules.name, x + 18, y + 38, "handb", 23, INK)
        ui.text(f"to {game.target:,}", x + w - 18, y + 41, "hand", 16, FADED, "midright")
        sides = game.sides
        for i, side in enumerate(sides):
            cy = y + 78 + 33 * i
            names = " & ".join(self.name(p) for p in sorted(side, key=lambda p: p != self.ME))
            ui.text(ui.fit(names, "handb" if self.ME in side else "hand", 18, 175), x + 18, cy, "handb" if self.ME in side else "hand", 18, INK)
            ui.text(f"{game.totals[side[0]]:,}", x + w - 18, cy, "handb", 19, INK, "midright")
            ui.line(x + 18, cy + 17, x + w - 18, cy + 17, PAPER_LINE)
        top, col = y + 78 + 33 * len(sides) + 6, (w - 30) / len(sides)
        ui.text("Hands", x + 18, top + 4, "ui", 14, FADED)
        rows = int((y + h - top - 24) // 23)
        for k, scores in enumerate(game.rounds[-rows:]):
            for i, side in enumerate(sides):
                got = sum(scores[side[0]])
                ui.text(f"+{got}" if got else "–", x + 15 + col * (i + 1) - 4, top + 28 + 23 * k, "hand", 16, INK if got else FADED, "midright")

    def hint(self):
        game = self.game
        if game.phase == D.OVER or self.age < self.MIX:
            return "" if game.phase == D.OVER else "Shuffling…"
        if game.current != self.ME:
            return f"{game.names[game.current]} is playing…"
        if game.can_draw:
            return "Nothing fits: take a tile from the boneyard."
        if game.can_knock:
            return "Nothing fits, so you have to knock."
        if not game.line:
            return "You start: any tile." if game.rules.fives else f"You start with the {label(game.opener)}."
        if self.picked is not None:
            return "Now choose where it goes." if len(game.places(self.picked)) > 1 else "Click it again, or its place on the table."
        if game.crossing:
            return "Your turn: the first double needs a tile on all four sides."
        return "Your turn: pick a tile, or drag it to the line."

    def main_button(self):
        """(label, usable, what it does) of the large button."""
        game = self.game
        if self.ME < 0:
            return "Stop watching", True, self.quit_game
        if self.mine and game.can_draw:
            return "Take a tile", True, self.act_draw
        if self.mine and game.can_knock:
            return "Knock", True, self.act_knock
        places = game.places(self.picked) if self.mine and self.picked is not None else []
        return "Play it", len(places) == 1, lambda: self.act_play(self.picked, places[0])

    def draw_controls(self):
        ui, game = self.ui, self.game
        if self.toast:
            text = ui.fit(self.toast[0], "bold", 20, 760)
            w = ui.width(text, "bold", 20) + 50
            ui.box((492 - w / 2, 124, w, 46), BRASS, 23, (122, 84, 34), 2)
            ui.text(text, 492, 146, "bold", 20, DARK, "center")
        ui.text(self.hint(), 32, 634, "bold", 18, BRASS if self.mine else SOFT)
        if self.ME >= 0 and game.hands[self.ME]:
            ui.text(f"{game.left([self.ME])} pips in your hand", 948, 634, "ui", 16, SOFT, "midright")
        for i, line in enumerate(self.news):
            ui.text(ui.fit(line, "ui", 15, 282), 982, 634 + 24 * i, "ui", 15, SOFT, alpha=110 + 145 * (i + 1) // len(self.news))
        if self.mode != "play":
            return
        text, usable, act = self.main_button()
        if ui.button((980, 502, 282, 50), text, usable, True, 20, (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER)):
            act()
            return
        if game.muggins and self.ME >= 0 and ui.button((980, 562, 282, 48), "Count my points!", game.phase == D.PLAY, size=18, key=(pygame.K_c,)):
            self.act_call(self.ME)
            return
        keys = [("Rules", "scoring"), ("Menu", "menu")]
        if self.app.talks:
            keys.insert(1, (self.app.chat_label, "chat"))
        wide = (288 - self.app.emoji_room) / len(keys)
        for k, (name, what) in enumerate(keys):
            if ui.button((980 + wide * k, 742, wide - 6, 42), name, primary=what == "chat" and bool(self.app.line.news), size=16):
                self.kick = None
                self.app.overlay = what
                return
        self.touch()

    def touch(self):
        """Clicks on the tiles, and dragging one of mine."""
        ui, game = self.ui, self.game
        if not self.mine:
            self.drag = None
            if self.game.current != self.ME:
                self.picked = None
            return
        if self.drag is not None:
            bone = self.sprites[self.drag]
            if ui.held:
                if self.pulled or math.hypot(ui.mouse[0] - self.grip[0], ui.mouse[1] - self.grip[1]) > 8:
                    self.pulled = True
                    bone.x, bone.y = ui.mouse
                return
            tile, self.drag = self.drag, None
            if self.pulled:
                spot = self.nearest_for(tile)
                if spot:
                    self.act_play(tile, spot)
                return
        if game.can_draw:
            for i, (t, x, y, w) in enumerate(self.yard_spots()):
                if ui.clicked((x - w / 2 - 4, y - w, w + 8, 2 * w)):
                    self.act_draw(i)
                    return
        spot = self.nearest(self.targets())
        if spot:
            ui.hot = True
            if ui.click:
                ui.click = None
                self.act_play(self.picked, spot[0])
                return
        for t, x, y, w in reversed(self.hand_spots()):
            if ui.clicked((x - w / 2 - 2, y - w, w + 4, 2 * w)):
                places = game.places(t)
                if not places:
                    self.say(f"The {label(t)} does not fit anywhere." if game.line else f"The {label(game.opener)} has to start.", 1.6)
                elif t == self.picked and len(places) == 1:
                    self.act_play(t, places[0])
                else:
                    self.picked = None if t == self.picked else t
                    if self.picked is not None:
                        self.sounds.play("tap")
                        self.drag, self.grip, self.pulled = t, ui.mouse, False
                return

    pulled, grip = False, (0, 0)

    def nearest_for(self, tile):
        """The side a tile was dropped at."""
        x, y = self.ui.mouse
        targets = self.targets()
        best = min(targets, key=lambda t: math.hypot(t[1] - x, t[2] - y), default=None)
        return best[0] if best and self.picked == tile and math.hypot(best[1] - x, best[2] - y) < 90 else None

    # -- the show, and after a hand --
    @property
    def entries(self):
        """Everyone with a tile of their own; or with the picture they have on the back of theirs."""
        cfg, wire, note = self.app.settings, self.wire, f"{self.level.name.lower()} computer"
        doubles = [t for t in range(27, -1, -1) if D.is_double(t)]
        found = []
        for i, name in enumerate(self.game.names):
            cpu = wire.players[i][1] if wire else i != self.ME
            skin = cfg.top if i == self.ME else wire.tops[i] if wire else ""
            words = ", ".join(w for w in (note if cpu else "", "your partner" if i in self.mates and i != self.ME else "") if w)
            found.append(Entry(name, words, "bone", skin, None) if skin else
                         Entry(name, words, "tile", "", (doubles[i], tuple(self.bones.paint) if wire or i == self.ME else CLASSIC)))
        return found

    def versus(self):
        game = self.game
        what = f"{game.rules.name} to {game.target:,}" + (" · partners" if game.partners else "") + (" · muggins" if game.muggins else "")
        computers = f" · {self.level.name.lower()} computers" if self.bots else ""
        return Versus(self.app, self.entries, "Dominoes", what + computers, "Shuffle the bones!")

    @property
    def title(self):
        game = self.game
        if not game.winners:
            return f"Hand {len(game.rounds)}"
        if self.ME in game.winners:
            return f"You and {game.names[(self.ME + 2) % 4]} win!" if game.partners else "You win!"
        return " and ".join(game.names[p] for p in game.winners) + (" win!" if game.partners else " wins!")

    @property
    def podium(self):
        game = self.game
        if self.mode != "over" or not game.winners or self.details:
            return None
        if self.stage is None:
            entries = [e._replace(name=self.name(i), score=f"{game.totals[i]:,}") for i, e in enumerate(self.entries)]
            self.stage = Podium(self.app, ranked(entries, [(i in game.winners, total) for i, total in enumerate(game.totals)]),
                                self.title, not self.app.SHOW)
        return self.stage

    @property
    def praise(self):
        return f"{self.broken} new record{'s' if self.broken > 1 else ''} in this game" if self.broken else ""

    def draw_result(self, dt):
        if self.podium:
            self.draw_podium(dt)
            return
        ui, game = self.ui, self.game
        sides = sorted(game.sides, key=lambda s: (-game.totals[s[0]], game.best not in s))
        tall = 62 if game.partners else 54
        h = 226 + tall * len(sides)
        x, y = 172, (H - h) / 2 + 30
        ui.shade(90)
        ui.box((x, y, 640, h), PAPER, 12)
        ui.text(self.title, x + 320, y + 46, "display", 38, INK, "center")
        fives = game.rules.fives
        for text, right in ((("in play", 430),) if fives else ()) + (("hand", 510), ("total", 604)):
            ui.text(text, x + right, y + 92, "ui", 16, FADED, "midright")
        for i, side in enumerate(sides):
            cy, won = y + 104 + tall * (i + .5), game.best in side
            if won:
                ui.box((x + 24, cy - tall / 2 + 3, 592, tall - 6), (250, 218, 140), 8)
            left = 0
            for k, p in enumerate(sorted(side, key=lambda p: p != self.ME)):
                line = cy + (28 * (k - .5) if len(side) > 1 else 0)
                ui.text(ui.fit(self.name(p), "handb" if won else "hand", 19, 130), x + 40, line, "handb" if won else "hand", 19, INK)
                hand = sorted(game.hands[p])
                step = min(17, 170 / max(1, len(hand)))
                for j, t in enumerate(hand):
                    self.bones.draw(t, x + 186 + step * j, line, 13, 0, 1, 255, False)
                if not hand:
                    ui.text("out", x + 180, line, "hand", 16, RED)
                left += len(hand)
            played, end = game.rounds[-1][side[0]]
            for text, right in (((f"+{played}" if played else "–", 430),) if fives else ()) + ((f"+{end}" if end else "–", 510), (f"{game.totals[side[0]]:,}", 604)):
                ui.text(text, x + right, cy, "handb" if won else "hand", 21, INK, "midright")
        cy = y + h - 96
        if game.blocked:
            ui.text("Nobody could play: the fewest pips win the difference.", x + 320, cy, "bold", 17, RED, "center")
        elif game.out is None:
            ui.text(f"{self.side_name(game.best)} got to {game.target:,} in the middle of the hand.", x + 320, cy, "bold", 17, RED, "center")
        elif self.broken:
            ui.text(self.praise, x + 320, cy, "handb", 18, RED, "center")
        if ui.button((x + 30, y + h - 72, 180, 50), self.leave_label, ink=True, size=18):
            self.leave_result()
        elif not self.decides:
            ui.text(f"Waiting for {self.wire.runner}…", x + 604, y + h - 47, "bold", 18, FADED, "midright")
        elif ui.button((x + 410, y + h - 72, 200, 50), "Play again" if game.winners else "Next hand", primary=True, key=(pygame.K_RETURN, pygame.K_SPACE)):
            self.play_again() if game.winners else self.next_hand()

    def next_hand(self):
        if self.wire:
            self.ask("next")
        else:
            self.game.deal()
            self.new_hand()

    def play_again(self):
        if self.wire:
            self.wire.say(t="start")                # the answer brings everyone to a new table
            return
        g = self.game
        self.app.scene = type(self)(self.app, g.names, g.target, g.kind, self.level.name.lower(), g.partners, g.muggins)
        self.app.introduce()

    @property
    def leave_label(self):
        over = bool(self.game.winners)
        return "Menu" if not over else "Change setup" if not self.wire else "Back to room" if self.decides else "Leave"

    def leave_result(self):
        if not self.game.winners:
            self.app.overlay = "menu"
        elif self.wire and self.decides:
            self.end_for_all()
        else:
            self.quit_game()

    def draw_help(self):
        draw_help(self.app)

    def quit_game(self):
        """Leave the table. Online the others play on."""
        if self.wire:
            self.wire.leave()
            self.app.go_lobby()
        else:
            self.app.go_domino()
