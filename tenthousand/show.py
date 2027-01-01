"""The show around a game: the players are introduced before it, and a podium after it.

Both are drawn with the few things the PC (ui.UI) and the phone (mobile.Screen) can do alike, on a wide
page of 1280 x 800 or on the tall page of a phone."""
import math
import random
from collections import namedtuple

import pygame

from . import dice3d
from .net import GAMES, SETS, show_time
from .ui import BRASS, CREAM, SOFT

CORNERS = (("red", (204, 48, 42)), ("blue", (48, 104, 214)), ("green", (44, 150, 88)),
           ("gold", (214, 158, 46)), ("purple", (138, 74, 194)), ("teal", (34, 156, 164)))
METAL = {1: (218, 168, 62), 2: (170, 178, 190), 3: (184, 116, 66)}
PLACES = {1: "1st", 2: "2nd", 3: "3rd"}
NIGHT, GOLD, WHITE = (15, 11, 20), (255, 214, 110), (255, 250, 236)
CONFETTI = (BRASS, CREAM, (206, 78, 62), (62, 152, 144), (120, 134, 200))

# kind: "dice", "cards", "bone", the back of a domino, or "face", an avatar that was made for them; skin: the picture on them; paint: body and pips of the dice without one.
Entry = namedtuple("Entry", "name note kind skin paint score place", defaults=("", 0))


def place_name(place):
    return PLACES.get(place, f"{place}th")


def ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def between(a, b, u):
    return a + (b - a) * u


def blend(a, b, u):
    return tuple(round(between(x, y, u)) for x, y in zip(a, b))


class Stage:
    def __init__(self, app, players):
        self.app, self.ui, self.sounds = app, app.ui, app.sounds
        self.cards = bool(players) and players[0].kind == "cards"
        avatars = [app.avatar(p.name) for p in players]
        self.players = [p._replace(kind="face", skin=skin) if skin else p for p, skin in zip(players, avatars)]
        self.t, self.cues = 0.0, []             # cues: (when, what happens), in order
        self.jolt = self.flash = 0.0
        self.bits = []                          # sparks: [x, y, vx, vy, seconds left, color, size]

    @property
    def page(self):
        """(width, height, whether it is the wide one)"""
        tall = getattr(self.ui, "H", None)
        return (720, tall, False) if tall else (1280, 800, True)

    def cue(self, when, what):
        self.cues.append((when, what))
        self.cues.sort(key=lambda c: c[0])

    def advance(self, dt):
        self.t += dt
        while self.cues and self.cues[0][0] <= self.t:
            self.cues.pop(0)[1]()
        self.jolt *= math.exp(-dt * 9)
        self.flash *= math.exp(-dt * 8)
        for bit in self.bits:
            bit[0] += bit[2] * dt
            bit[1] += bit[3] * dt
            bit[3] += 900 * dt
            bit[4] -= dt
        self.bits = [b for b in self.bits if b[4] > 0]

    def slam(self, x, y, color, force=1.0):
        """Something heavy lands."""
        self.sounds.play("slam", force)
        self.jolt, self.flash = 16 * force, .55 * force
        self.burst(x, y, color, force)

    def burst(self, x, y, color, force=1.0):
        for _ in range(int(34 * force)):
            way, speed = random.uniform(0, 2 * math.pi), random.uniform(250, 900) * force
            self.bits.append([x, y, math.cos(way) * speed, math.sin(way) * speed - 200, random.uniform(.4, 1.0),
                              random.choice((color, GOLD, WHITE)), random.uniform(4, 11)])

    # -- drawing --
    def shaken(self, draw):
        """Draw with the whole page shaking."""
        ui, at = self.ui, (self.ui.ox, self.ui.oy)
        ui.ox += self.jolt * ui.s * math.sin(self.t * 71)
        ui.oy += self.jolt * ui.s * math.cos(self.t * 59)
        try:
            draw()
        finally:
            ui.ox, ui.oy = at

    def rays(self, x, y, color, n=14):
        """A dark room with beams of light turning around x, y."""
        ui = self.ui
        ui.veil(blend(NIGHT, color, .16), 255)
        beam = blend(NIGHT, color, .30)
        for k in range(n):
            a, half = self.t * .22 + 2 * math.pi * k / n, math.pi / n / 2
            ui.shape([(x, y), *((x + 1700 * math.cos(b), y + 1700 * math.sin(b)) for b in (a - half, a + half))], beam)

    def sparks(self):
        for x, y, vx, vy, left, color, size in self.bits:
            r, a = size * min(1, left * 3), self.t * 9 + x
            self.ui.shape([(x + r * math.cos(a + k * math.pi / 2), y + r * math.sin(a + k * math.pi / 2)) for k in range(4)], color)

    def after(self):
        if self.flash > .02:
            self.ui.veil(WHITE, int(255 * self.flash))

    def portrait(self, p, x, y, size, base=None, turn=0.0, alpha=255):
        """What a player plays with: about size wide and high. base: the size to scale it from while it moves."""
        ui, base = self.ui, base or size
        if p.kind == "tile":                    # its paint is the tile and the colors
            ui.bone(*p.paint, x, y, size * .5, turn + 8 * math.sin(self.t * 1.3 + len(p.name)), alpha)
        elif p.kind == "face":
            ui.picture("dice", p.skin, x, y, base * (.8 if self.cards else 1), size / base, turn, alpha)
        elif p.kind == "dice" and not ui.skins.get(p.skin):
            r = dice3d.rot((.35, 1, .3), self.t * 1.5 + len(p.name))
            ui.big_die(x, y, size * .56, dice3d.mul(r, dice3d.FACE_UP[5]), *p.paint)
        else:
            ui.picture(p.kind, p.skin, x, y, base * {"dice": 1, "bone": .5}.get(p.kind, .72), size / base, turn, alpha)

    def big_text(self, text, x, y, size, color, width, alpha=255, under=(24, 10, 14)):
        """Fits the width, with a dark edge below."""
        size = min(size, size * width / max(1, self.ui.width(text, "display", size)))
        d = size * .045
        self.ui.text(text, x + d, y + d * 1.3, "display", size, under, "center", alpha)
        self.ui.text(text, x, y, "display", size, color, "center", alpha)


class Versus(Stage):
    """Everyone is introduced, one after the other and as large as the screen allows, and then faces the others."""
    FROM = .5

    def __init__(self, app, players, title, line, ready):
        super().__init__(app, players)
        self.title, self.line, self.ready = title, line, ready
        self.each, self.end = show_time(len(players))
        self.met = self.FROM + self.each * len(players)         # when all of them are there
        self.cue(0, lambda: self.sounds.play("ring", .8))
        for i in range(len(players)):
            at = self.FROM + self.each * i
            self.cue(at, lambda: self.sounds.play("whoosh", .7))
            self.cue(at + .24, lambda i=i: self.slam(*self.middle[:2], CORNERS[i][1], .8))
            self.cue(at + self.each - .28, lambda: self.sounds.play("whoosh", .5))
        self.cue(self.met + .32, self.clash)
        self.cue(self.met + 1.15, lambda: self.sounds.play("ring"))

    def clash(self):
        for k, (x, y, _) in enumerate(self.versus):
            self.slam(x, y, (230, 60, 40), 1.0 if k == 0 else .5)

    @property
    def done(self):
        return self.t >= self.end

    # -- where things go --
    @property
    def middle(self):
        """(x, y, size) of the one being introduced."""
        w, h, wide = self.page
        return (640, 335, 540) if wide else (360, h * .42, 620)

    @property
    def slots(self):
        """[(x, y, size, y of the name, size of the name, width of the name)] for all of them together."""
        w, h, wide = self.page
        n, cards = len(self.players), self.cards
        if wide and n == 2:
            return [(x, 378, 430, 646, 50, 520) for x in (310, 970)]
        if wide:
            pitch = 1210 / n
            size = min(400, pitch * (1.22 if cards else .94))
            return [(640 + (i - (n - 1) / 2) * pitch, 375, size, 375 + size / 2 + 46, 40, pitch - 16) for i in range(n)]
        if n == 2:
            size = min(500, (h - 490) / 2)
            return [(320, 208 + size / 2, size, 138, 50, 610), (400, h - 212 - size / 2, size, h - 166, 50, 610)]
        rows = -(-n // 2)
        cell = (h - 270) / rows
        size = min(400 if cards else 320, cell - 90)
        return [(360 if i == n - 1 and n % 2 else 190 + 340 * (i % 2), 140 + cell * (i // 2) + size / 2, size,
                 140 + cell * (i // 2) + size + 28, 36, 330) for i in range(n)]

    @property
    def versus(self):
        """[(x, y, size)] of every VS: between neighbours."""
        s = self.slots
        if len(s) == 2:
            return [((s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2, 210)]
        return [((a[0] + b[0]) / 2, a[1] + a[2] * .42, 58) for a, b in zip(s, s[1:]) if a[1] == b[1]]

    # -- drawing --
    def draw(self, dt):
        self.advance(dt)
        self.shaken(self.paint)
        self.after()
        fade = max(1 - self.t / .25, 1 - (self.end - self.t) / .3)
        if fade > 0:
            self.ui.veil((8, 5, 6), int(255 * min(1, fade)))

    def paint(self):
        ui, (w, h, wide), t = self.ui, self.page, self.t
        n, (mx, my, big) = len(self.players), self.middle
        i = int((t - self.FROM) // self.each) if t >= self.FROM else -1     # who is being introduced
        u = (t - self.FROM - self.each * i) / self.each if 0 <= i < n else 0
        color = CORNERS[max(0, min(n - 1, i))][1]
        if n == 2 and i >= n:
            self.halves()
        else:
            self.rays(mx, my, color if i < n else CORNERS[3][1])
        fly = ease((u * self.each - (self.each - .3)) / .3)                 # to its place
        for k, (p, slot) in enumerate(zip(self.players, self.slots)):
            if k < i:
                self.stand(k, p, slot, 1.0)
        if 0 <= i < n:
            p, (x, y, size, *_) = self.players[i], self.slots[i]
            if i:
                ui.veil(NIGHT, int(190 * (1 - fly)))
            fall = min(1, u * self.each / .24)
            now = big * between(2.3, 1, fall * fall) if fall < 1 else big * (1 + .05 * u)
            if fly:
                now = between(now, size, fly)
            ui.glow(mx, my, big * .85, CORNERS[i][1], .55 * (1 - fly) * fall)
            self.portrait(p, between(mx, x, fly), between(my, y, fly), now, big, turn=(1 - fall) * (-16 if i % 2 else 16),
                          alpha=int(255 * min(1, fall * 1.6)))
            if fly:
                self.stand(i, p, self.slots[i], fly, False)
            show = min(1, max(0, (u * self.each - .2) / .15)) * (1 - fly)
            if show:
                a, below = int(255 * show), my + big / 2 + (44 if wide else 60)
                ui.text(f"In the {CORNERS[i][0]} corner", mx + (1 - show) * 200, below, "bold", 24 if wide else 32, SOFT, "center", a)
                self.big_text(p.name, mx - (1 - show) * 200, below + (58 if wide else 76), 78 if wide else 92, WHITE, w - 80, a)
        if i >= n:
            self.meet(t - self.met)
        self.sparks()

    def halves(self):
        """The red corner and the blue one."""
        w, h, wide = self.page
        ui, far, sway = self.ui, 1500, 10 * math.sin(self.t * 2)
        (_, a), (_, b) = CORNERS[:2]
        ui.veil(blend(NIGHT, b, .34), 255)
        edge = [(w * .60 + sway, -far), (w * .60 + sway, 0), (w * .40 + sway, h), (w * .40 + sway, h + far)] if wide else [
            (w + far, h * .5 - 90 - .12 * far + sway), (w, h * .5 - 90 + sway), (0, h * .5 + 90 + sway), (-far, h * .5 + 90 + .12 * far + sway)]
        rest = [(-far, h + far), (-far, -far)] if wide else [(-far, -far), (w + far, -far)]
        ui.shape(edge + rest, blend(NIGHT, a, .38))
        ui.shape(edge + [(x + (14 if wide else 0), y + (0 if wide else 14)) for x, y in reversed(edge)], GOLD)

    def stand(self, k, p, slot, there, body=True):
        """One of them in their place."""
        ui, (x, y, size, name_y, name_size, room) = self.ui, slot
        wide = self.page[2]
        if body:
            idle = self.t * 1.7 + 2 * k
            ui.glow(x, y, size * .8, CORNERS[k][1], .42)
            self.portrait(p, x, y + 6 * math.sin(idle), size, turn=1.6 * math.sin(idle * .8))
        a = int(255 * there)
        self.big_text(p.name, x, name_y, name_size, WHITE, room, a)
        if p.note:
            ui.text(p.note, x, name_y + (36 if wide else 40), "ui", 20 if wide else 25, SOFT, "center", a)

    def plate(self, x, y, w, h, a):
        """Something dark behind text, whatever else is there."""
        self.ui.box((x - w / 2, y - h / 2, w, h), NIGHT, 16, alpha=int(a * .72))

    def meet(self, t):
        ui, (w, h, wide) = self.ui, self.page
        if t > .1:
            fall = min(1, (t - .1) / .22)
            for x, y, size in self.versus:
                now = size * (between(5, 1, fall * fall) if fall < 1 else 1 + .04 * math.sin(self.t * 5))
                now = round(now / 6) * 6                            # few sizes, so that few fonts are needed
                ui.glow(x, y, size * 1.1, (255, 120, 40), .7 * fall)
                self.big_text("VS", x, y, now, GOLD, 2000, int(255 * fall), (120, 16, 16))
        a = int(255 * min(1, max(0, (t - .4) / .25)))
        self.plate(w / 2, 66 if wide else 58, max(ui.width(self.title, "display", 56), ui.width(self.line, "ui", 20) if wide else 0) + 70,
                   108 if wide else 80, a)
        self.big_text(self.title, w / 2, 58, 56 if wide else 54, BRASS, w - 60, a)
        if wide:
            ui.text(self.line, w / 2, 100, "ui", 20, SOFT, "center", a)
        a = int(255 * min(1, max(0, (t - 1.1) / .15)))
        if a:
            self.plate(w / 2, h - (44 if wide else 62), min(w - 30, ui.width(self.ready, "display", 52 if wide else 60) + 90), 66 if wide else 84, a)
            self.big_text(self.ready, w / 2, h - (44 if wide else 62), (52 if wide else 60) * (1 + .03 * math.sin(self.t * 9)), GOLD, w - 60, a)


class Prize(Stage):
    """A set of pictures that was won lands, one piece after the other."""
    USES = {"cards": "For the back of your cards", "dice": "For your dice", "face": "For next to your name", "bone": "For the back of your dominoes"}

    def __init__(self, app, which, pieces):
        super().__init__(app, [])
        self.set, self.pieces = which, pieces
        game, self.level = SETS[which]
        self.title = GAMES.get(game, game.title())
        self.cue(0, lambda: self.sounds.play("drums", .8))
        self.at = [.9 + .55 * k for k in range(len(pieces))]
        for k, at in enumerate(self.at):
            self.cue(at, lambda: self.sounds.play("whoosh", .6))
            self.cue(at + .24, lambda k=k: self.slam(*self.spots[k][:2], self.color, .7))
        self.end = self.at[-1] + .8
        self.cue(self.at[-1] + .4, lambda: self.sounds.play("fanfare"))

    @property
    def color(self):
        return METAL[{"easy": 3, "medium": 2, "hard": 1}[self.level]]

    @property
    def spots(self):
        """[(x, y, size, where its caption is)]"""
        w, h, wide = self.page
        n = len(self.pieces)
        if wide:
            pitch, size = (380, 330) if n < 4 else (300, 270)
            return [(640 + (k - (n - 1) / 2) * pitch, 400, size, 600) for k in range(n)]
        if n < 3:
            return [(w / 2 + (k - (n - 1) / 2) * 340, h * .45, 310, h * .45 + 230) for k in range(n)]
        if n == 4:
            size = min(320, (h - 660) / 2)
            return [(x, y, size, y + size / 2 + 30) for y in (270 + size / 2, 360 + size * 1.5) for x in (190, 530)]
        size = min(400, (h - 660) / 2)
        top = 270 + size / 2
        return [(w / 2, top, size, top + size / 2 + 30)] + [(x, top + size + 90, min(size, 320), top + size * 1.5 + 100) for x in (190, 530)]

    def draw(self, dt):
        """True to put the set on, False not to, None while nothing was decided."""
        self.advance(dt)
        self.shaken(self.paint)
        self.after()
        ui, (w, h, wide) = self.ui, self.page
        if self.t < self.end:
            if ui.click or ui.keys:             # they want to see it all at once
                self.t, self.cues = self.end, []
                self.sounds.play("fanfare")
                ui.click, ui.keys = None, []
            return None
        yes, no = ((400, 700, 280, 60), (696, 700, 184, 60)) if wide else ((30, h - 130, 400, 96), (446, h - 130, 244, 96))
        size = 21 if wide else 32
        if ui.button(yes, "Put them on", True, True, size, (pygame.K_RETURN, pygame.K_KP_ENTER)):
            return True
        return False if ui.button(no, "Not now", size=size - 2, key=(pygame.K_ESCAPE,)) else None

    def paint(self):
        ui, (w, h, wide) = self.ui, self.page
        self.rays(w / 2, h * .48, self.color)
        self.big_text("You won a new set!", w / 2, 84 if wide else 100, 76 if wide else 78, GOLD, w - 60, 255, (110, 30, 16))
        ui.text(f"{self.title}: you beat {self.level} computers", w / 2, 156 if wide else 184, "bold", 24 if wide else 30, WHITE, "center")
        for (use, skin), at, (x, y, size, below) in zip(self.pieces, self.at, self.spots):
            t = self.t - at
            if t <= 0:
                continue
            fall = min(1, t / .24)
            ui.glow(x, y, size * .8, self.color, .5 * fall)
            wide_ = size * {"cards": .68, "bone": .5}.get(use, 1)
            ui.picture(use if use in ("cards", "bone") else "dice", skin, x, y + 5 * math.sin(self.t * 1.7 + at * 4) * (fall == 1), wide_,
                       between(2.2, 1, fall * fall), (1 - fall) * 14 + 1.5 * math.sin(self.t * 1.3 + at * 5) * (fall == 1), int(255 * min(1, fall * 1.6)))
            ui.text(self.USES[use], x, below, "ui", 20 if wide else 26, CREAM, "center", int(255 * min(1, max(0, (t - .3) / .2))))
        ui.text("You can change them at any time under Rewards.", w / 2, 660 if wide else h - 166, "ui", 18 if wide else 26, SOFT, "center")
        self.sparks()


class Gift(Stage):
    """An emoji that not everybody has was obtained: it lands, and plays once. kind: "day" for one that is only given out on
    certain days, "earned" for something rare, "own" for one that was made for them, perhaps with an avatar."""
    LANDS, FROM = .9, 1.5                       # when
    SAYS = {"day": ("One time only!", "You have obtained a one-time-only emoji", (44, 150, 88)),
            "earned": ("Legendary!", "You have earned a legendary emoji", (150, 96, 20)),
            "own": ("Just for you!", "", (78, 62, 190))}

    def __init__(self, app, key, when, kind="day", avatar=""):
        super().__init__(app, [])
        self.key, self.when, self.kind, self.avatar = key, when, kind, avatar
        self.name, self.plays = app.ui.emotes.emojis.all[key].name, app.ui.emotes.length(key)
        self.end = self.FROM + self.plays
        self.cue(0, lambda: self.sounds.play("drums", .8))
        self.cue(self.LANDS, lambda: self.sounds.play("whoosh", .6))
        self.cue(self.LANDS + .24, lambda: self.slam(*self.middle[:2], GOLD))
        if avatar:                              # lands beside it
            self.cue(self.LANDS + .3, lambda: self.sounds.play("whoosh", .6))
            self.cue(self.LANDS + .54, lambda: self.slam(*self.beside[1], GOLD, .8))
        self.play()

    def play(self):
        self.cue(self.FROM, lambda: self.ui.emotes.ring(self.key))
        for k in range(6):                      # fireworks around it
            self.cue(self.FROM + self.plays * (.35 + .1 * k), lambda k=k: self.firework(k))

    def firework(self, k):
        x, y, size = self.middle
        room = self.page[0] / 2 - 60
        self.burst(x + (-1) ** k * min(room, size * (.62 + .09 * (k % 3))), y - size * (.1 + .13 * (k * 2 % 3)),
                   (GOLD, (70, 200, 120), (226, 70, 62))[k % 3], .9)

    @property
    def middle(self):
        """(x, y, size)"""
        w, h, wide = self.page
        return (640, 392, 400) if wide else (w / 2, h * .45, 560)

    @property
    def beside(self):
        """Where the emoji is and where the avatar, and the size of both."""
        x, y, size = self.middle
        if not self.avatar:
            return (x, y), None, size
        apart, size = (225, 380) if self.page[2] else (172, 330)
        return (x - apart, y), (x + apart, y), size

    def draw(self, dt):
        """True when they have seen it."""
        self.advance(dt)
        self.shaken(self.paint)
        self.after()
        ui, (w, h, wide) = self.ui, self.page
        if self.t < self.end:
            if ui.click or ui.keys:             # they want to see it all at once
                self.t, self.cues = self.end, []
                ui.click, ui.keys = None, []
            return False
        yes, again = ((400, 712, 280, 60), (696, 712, 184, 60)) if wide else ((30, h - 130, 400, 96), (446, h - 130, 244, 96))
        size = 21 if wide else 32
        if ui.button(again, "Once more", size=size - 2):
            self.t, self.cues = self.FROM, []
            self.play()
        return ui.button(yes, "It's mine!", True, True, size, (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE))

    def paint(self):
        ui, (w, h, wide), (title, line, color) = self.ui, self.page, self.SAYS[self.kind]
        self.rays(*self.middle[:2], color)
        (x, y), other, size = self.beside
        self.big_text(title, w / 2, 78 if wide else 100, 80 if wide else 92, GOLD, w - 60, 255, blend(NIGHT, color, .4))
        line, big = line or self.when, 25 if wide else 33
        ui.text(line, w / 2, 146 if wide else 188, "bold", min(big, big * (w - 50) / max(1, ui.width(line, "bold", big))), WHITE, "center")
        fall = min(1, (self.t - self.LANDS - .3) / .24)
        if other and fall > 0:
            ui.glow(*other, size * .8, GOLD, .5 * fall)
            ui.picture("dice", self.avatar, other[0], other[1] + 4 * math.sin(self.t * 1.7 + 2) * (fall == 1), size, between(2.2, 1, fall * fall))
        fall = min(1, (self.t - self.LANDS) / .24)
        if fall > 0:
            ui.glow(x, y, size * .8, GOLD, .5 * fall)
            ui.emotes.draw(self.key, x, y + 4 * math.sin(self.t * 1.7) * (fall == 1), round(size * between(2.2, 1, fall * fall)),
                           max(0, self.t - self.FROM))
        a = int(255 * min(1, max(0, (self.t - self.LANDS - .3) / .3)))
        if a:
            below = y + size / 2 + (34 if wide else 62)
            self.big_text(self.name, w / 2, below, 46 if wide else 56, WHITE, w - 60, a)
            words = [{"day": f"Only for those who were signed in on {self.when}.", "earned": self.when, "own": "Nobody else can use them."}[self.kind],
                     "They are yours to keep." if self.kind == "own" else "It is yours to keep."]
            for k, line in enumerate([" ".join(words)] if wide else words):
                ui.text(ui.fit(line, "ui", 20 if wide else 28, w - 40), w / 2, below + (44 if wide else 62) + 40 * k, "ui", 20 if wide else 28, CREAM, "center", a)
        self.sparks()


class Podium(Stage):
    """Third, second, and then the winner."""
    def __init__(self, app, players, title, still=False):
        """players: the best one first. still: without the show."""
        super().__init__(app, players)
        self.title = title
        top = min(3, len(players))
        self.at = {k: .4 + 1.05 * (top - 1 - k) for k in range(1, top)}      # when who comes, by rank
        self.at[0] = roll = .4 + 1.05 * (top - 1)
        self.won = roll + 1.45                                      # when the winner is shown
        self.end = self.won + 1.9
        for k in range(1, top):
            self.cue(self.at[k], lambda: self.sounds.play("whoosh", .6))
            self.cue(self.at[k] + .62, lambda k=k: self.slam(*self.spots[k][:2], METAL[min(3, players[k].place)], .5))
        self.cue(roll, lambda: self.sounds.play("drums", .9))
        self.cue(self.won, self.crown)
        self.cue(self.won + 1.62, lambda: self.slam(*self.spots[0][:2], GOLD, .5))
        self.confetti = []
        if still:
            self.skip()

    def crown(self):
        w, h, _ = self.page
        self.slam(w / 2, h * .42, GOLD)
        self.cheer()

    def cheer(self):
        w, h, _ = self.page
        self.sounds.play("fanfare")
        self.sounds.play("crowd", .7)
        self.confetti = [[random.uniform(0, w), random.uniform(-h, 0), random.uniform(130, 280), random.uniform(0, 6),
                          random.choice(CONFETTI)] for _ in range(110)]

    @property
    def done(self):
        return self.t >= self.end

    def skip(self):
        if self.t < self.won:
            self.cheer()
        self.t, self.cues = max(self.t, self.end), []

    # -- where things go --
    @property
    def rest(self):
        return self.players[3:]

    @property
    def floor(self):
        w, h, wide = self.page
        return 690 if wide else h - 250 - (46 * len(self.rest) + 16 if self.rest else 0)

    @property
    def blocks(self):
        """[(middle, width, height)] by rank."""
        w, h, wide = self.page
        pitch = 262 if wide else 228
        order = {1: [0], 2: [.5, -.5], 3: [0, -1, 1]}[min(3, len(self.players))]
        tall = {1: 250, 2: 200, 3: 150} if wide else {1: 280, 2: 230, 3: 180}
        return [(w / 2 + pitch * at, pitch - 8, tall[min(3, p.place)]) for at, p in zip(order, self.players)]

    @property
    def spots(self):
        """[(x, y, size)]: where the pictures stand."""
        w, h, wide = self.page
        room = self.floor - 258 - (150 if wide else 200)
        first = min(270 if wide else 330, room)
        return [(x, self.floor - tall - 8 - size / 2, size)
                for k, (x, _, tall) in enumerate(self.blocks) for size in [first if k == 0 else min(first * .85, 200 if wide else 215)]]

    # -- drawing --
    def draw(self, dt, news=""):
        self.advance(dt)
        self.shaken(lambda: self.paint(dt, news))
        self.after()

    def paint(self, dt, news):
        ui, (w, h, wide), t = self.ui, self.page, self.t
        x0, y0, size0 = self.spots[0]
        self.rays(x0, y0, CORNERS[3][1] if t >= self.won else CORNERS[4][1])
        ui.shape([(-1500, self.floor), (w + 1500, self.floor), (w + 1500, h + 1500), (-1500, h + 1500)], (24, 16, 22))
        for bit in self.confetti:
            bit[1] += bit[2] * dt
            bit[3] += dt * 5
            if bit[1] > h + 30:
                bit[1] = -30
            half, x = 2 + 5 * abs(math.sin(bit[3])), bit[0] + 16 * math.sin(bit[3] * .5)
            ui.shape([(x - half, bit[1] - 7), (x + half, bit[1] - 7), (x + half, bit[1] + 7), (x - half, bit[1] + 7)], bit[4])
        if t < self.won:
            self.big_text("And the winner is…" if t > self.at[0] else "The final ranking", w / 2, 84, 54 if wide else 60, SOFT, w - 60)
        for k in range(min(3, len(self.players)) - 1, -1, -1):
            self.step(k, t - self.at[k])
        if t >= self.won:
            u = t - self.won
            fly = ease((u - 1.2) / .42)
            fall = min(1, u / .12)
            big = 470 if wide else 600
            now = between(big * between(1.6, 1, fall) * (1 + .04 * min(1, u)), size0, fly)
            x, y = between(w / 2, x0, fly), between(h * .46, y0, fly)
            if fly < 1:
                ui.veil(NIGHT, int(150 * (1 - fly)))
            ui.glow(x, y, now * .95, (255, 170, 50), .75)
            idle = 5 * math.sin(self.t * 1.8) * fly
            self.portrait(self.players[0], x, y + idle, now, None if fly == 1 else big, turn=1.4 * math.sin(self.t * 1.3) * fly)
            self.big_text(self.title, w / 2, 76 if wide else 92, 84 if wide else 92, GOLD, w - 70, 255, (110, 30, 16))
            a = int(255 * min(1, max(0, (u - 1.6) / .3)))
            if a:
                self.others(a)
                if news:
                    size = 20 if wide else 28
                    while size > 14 and ui.width(news, "bold", size) > w - 40:
                        size -= 1
                    ui.text(news, w / 2, 134 if wide else 162, "bold", size, WHITE, "center", a)
        self.sparks()

    def step(self, k, t):
        """A step of the podium rises, and whoever belongs there lands on it."""
        if t <= 0:
            return
        ui, p, wide = self.ui, self.players[k], self.page[2]
        (x, wd, tall), (px, py, size) = self.blocks[k], self.spots[k]
        metal, up = METAL[min(3, p.place)], ease(t / .45)
        top = self.floor - tall * up
        ui.box((x - wd / 2, top, wd, tall * up), blend(metal, NIGHT, .45), 6)
        ui.box((x - wd / 2, top, wd, 14), blend(metal, WHITE, .25), 4)
        known = k > 0 or self.t >= self.won
        if up == 1:
            y = top + (52 if wide else 58)
            self.big_text(place_name(p.place), x, y, 46 if wide else 56, blend(metal, WHITE, .5), wd - 20)
            if known:
                seen = int(255 * min(1, max(0, (t - .6) / .2)))
                ui.text(ui.fit(p.name, "bold", 24 if wide else 31, wd - 16), x, y + (34 if wide else 42), "bold", 24 if wide else 31, WHITE, "center", seen)
                ui.text(p.score, x, y + (68 if wide else 84), "ui", 23 if wide else 30, CREAM, "center", seen)
        if k and t > .45:
            fall = min(1, (t - .45) / .17)
            ui.glow(px, py, size * .75, metal, .4 * fall)
            idle = 3 * math.sin(self.t * 1.6 + k)
            self.portrait(p, px, py - 420 * (1 - fall * fall) + idle, size, turn=(1 - fall) * 20 + math.sin(self.t + k))

    def others(self, a):
        """Those who did not make it onto the podium."""
        ui, (w, h, wide) = self.ui, self.page
        for i, p in enumerate(self.rest):
            if wide:
                y = self.floor - 34 - 44 * (len(self.rest) - 1 - i)
                ui.text(place_name(p.place), 1048, y, "bold", 19, SOFT, alpha=a)
                ui.text(ui.fit(p.name, "bold", 20, 100), 1092, y, "bold", 20, WHITE, alpha=a)
                ui.text(p.score, 1262, y, "ui", 19, CREAM, "midright", a)
            else:
                y = self.floor + 46 + 46 * i
                ui.text(place_name(p.place), 60, y, "bold", 28, SOFT, alpha=a)
                ui.text(ui.fit(p.name, "bold", 30, 360), 140, y, "bold", 30, WHITE, alpha=a)
                ui.text(p.score, 660, y, "ui", 29, CREAM, "midright", a)


def ranked(entries, order):
    """The entries best first, each with its place. order: what each is judged by; the higher the better."""
    best = sorted(range(len(entries)), key=lambda i: order[i], reverse=True)
    return [entries[i]._replace(place=1 + sum(o > order[i] for o in order)) for i in best]
