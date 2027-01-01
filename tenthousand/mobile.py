"""The phone version: upright screens for the same game.

Rules, turns, online play and records are the Windows game's own code. Only the
drawing is new. Nothing is painted here: every frame becomes a list of drawing
commands, one per line, which the Android side (GameView.java) carries out.
tools/phone.py does the same on a PC, to try the screens without a phone.
"""
import colorsys
import math
import os
import random
from pathlib import Path

import pygame

from . import VERSION, ai, dice3d, update
from . import app as A
from . import domino as D
from . import holdem as H
from . import rummy as R
from . import spades as S
from . import domino_ai, domino_table, emotes, holdem_ai, holdem_table, home, rummy_ai, rummy_table, spades_ai, spades_table
from .app import BUSTS, SWATCHES, contrast, scoring_lines
from .emojis import Emojis
from .lobby import STATES, Lobby
from .net import GAMES, MAX_PLAYERS, in_the_open, size_of
from .purses import PRIZES
from .records import PAGES, Records, shown
from .rules import WINNING_SCORE
from .spades_table import bid_name
from .skins import Skins
from .ui import (BRASS, BRASS_HOT, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, PAPER_LINE, RED, SOFT, UI)

W, MIN_H = 720, 1280                    # the page; taller phones get a taller page
BACK = (pygame.K_ESCAPE,)
PALE = (158, 196, 188)
GOLD = (250, 218, 140)


class Screen(UI):
    """The same drawing helpers, writing commands instead of painting."""
    def __init__(self, platform):
        self.platform = platform
        self.mouse, self.click, self.held, self.down = (-1, -1), None, False, False
        self.keys, self.typed, self.hot = [], "", False
        self.on_tap = lambda: None
        self.waiting = None             # what to do with the text being typed
        self.out, self._widths = [], {}
        self.fit_to(W, MIN_H, 0, 0)

    def fit_to(self, w, h, top, bottom):
        """top and bottom are kept clear for the camera and the system bars."""
        self.size = w, h
        tall = h - top - bottom
        self.s = max(.1, min(w / W, tall / MIN_H))
        self.H = tall / self.s
        self.ox, self.oy = (w - W * self.s) / 2, top

    def put(self, *parts):
        self.out.append("\t".join(f"{p:.1f}" if isinstance(p, float) else str(p) for p in parts))

    @staticmethod
    def ink(color, alpha=255):
        r, g, b = (max(0, min(255, int(c))) for c in color[:3])
        return f"{max(0, min(255, int(alpha))):02x}{r:02x}{g:02x}{b:02x}"

    def area(self, r):
        x, y = self.pt(r[0], r[1])
        return float(x), float(y), float(r[2] * self.s), float(r[3] * self.s)

    def width(self, text, font, size):
        key = text, font
        if key not in self._widths:
            if len(self._widths) > 2000:
                self._widths.clear()
            self._widths[key] = self.platform.width(text, font)     # at size 100
        return self._widths[key] * size / 100

    def text(self, text, x, y, font="ui", size=28, color=CREAM, anchor="midleft", alpha=255):
        x, y = self.pt(x, y)
        text = "".join(c for c in str(text) if c.isprintable())
        self.put("T", float(x), float(y), font, float(size * self.s), self.ink(color, alpha),
                 {"midleft": 0, "center": 1, "midright": 2}[anchor], text)

    def box(self, r, color, radius=16, border=None, line=2, alpha=255):
        self.put("B", *self.area(r), float(radius * self.s), self.ink(color, alpha),
                 self.ink(border, alpha) if border else "0", float(line * self.s))

    def line(self, x1, y1, x2, y2, color, width=2):
        a, b = self.pt(x1, y1), self.pt(x2, y2)
        self.put("L", float(a[0]), float(a[1]), float(b[0]), float(b[1]), self.ink(color), float(width * self.s))

    def veil(self, color, alpha):
        self.put("V", self.ink(color, alpha))

    def shape(self, points, color):
        self.put("Y", self.ink(color), *(float(v) for x, y in points for v in self.pt(x, y)))

    def glow(self, x, y, radius, color, strength):
        x, y = self.pt(x, y)
        if strength > .01 and radius > 1:
            self.put("G", float(x), float(y), float(radius * self.s), self.ink(color, 255 * strength))

    def picture(self, kind, skin, x, y, w, scale=1.0, turn=0.0, alpha=255):
        if kind == "bone":
            self.tile(None, domino_table.CLASSIC, x, y, w * scale, turn, alpha, back=skin)
            return
        x, y = self.pt(x, y)
        self.put("I", float(x), float(y), float(w * self.s), f"{scale:.4f}", f"{turn:.2f}", int(alpha), kind, self.skins.big(skin) or "")

    def big_die(self, x, y, side, r, body, pips):
        self.die(x, y, side, r, body, pips)

    def banner(self, key, r, name):
        """The picture of a game, the server's if it has one; name is for whoever cannot see it."""
        self.put("N", *self.area(r), float(14 * self.s), key, name, self.skins.banner(key) or "")

    def wood(self):
        self.put("W")

    def tray(self, r):
        self.put("F", *self.area(r), float(self.s))

    def paper(self, r):
        self.put("P", *self.area(r), float(self.s))

    def die(self, x, y, side, r, body, pips, skin="", dim=False):
        """skin: the name of a picture for its faces. Android has been given the picture itself."""
        x, y = self.pt(x, y)
        self.put("D", float(x), float(y), float(side * self.s), *(f"{v:.4f}" for row in r for v in row),
                 self.ink(body), self.ink(pips), int(dim), self.skins.get(skin) or "")

    def face(self, x, y, size, look):
        """What stands next to someone's name: their avatar, or a die in their colors."""
        if self.skins.get(look[2]):
            self.picture("dice", look[2], x, y, size * 1.15)
        else:
            self.die(x, y, size * .85, dice3d.FACE_UP[5], *look[:2])

    def card(self, x, y, w, card, share=1.0, dim=False, back=""):
        """A playing card with its top left corner at x, y; card None is the back, with the picture called
        back if there is one. share: how much of its width shows while it turns over."""
        x, y = self.pt(x + w / 2, y)
        self.put("C", float(x), float(y), float(w * self.s), f"{share:.3f}", -1 if card is None else card, int(dim),
                 card is None and self.skins.get(back) or "")

    def bone(self, tile, paint, x, y, w, turn, alpha=255, shadow=False, back=""):
        self.tile(tile, paint, x, y, w, turn, alpha, shadow, back=back)

    def tile(self, tile, paint, x, y, w, turn=0, alpha=255, shadow=False, share=1.0, back=""):
        """A domino, or its back if tile is None, with the picture called back if there is one. share: how much of its width shows while it turns over."""
        body, pip = paint[2] if tile is None else paint[0], paint[1]
        art = tile is None and back and (self.skins.big if w * self.s > 180 else self.skins.get)(back) or ""
        edge, gold = domino_table.trim(body, tile is None)
        a, b = (-1, -1) if tile is None else D.TILES[tile]
        x, y = self.pt(x, y)
        self.put("M", float(x), float(y), float(w * self.s), f"{turn:.1f}", f"{share:.3f}", a, b, self.ink(body), self.ink(edge), self.ink(gold),
                 self.ink(pip), self.ink([(p + q) / 2 for p, q in zip(body, pip)]), int(alpha), int(shadow), art)

    def shadow(self, x, y, side, soft):
        x, y = self.pt(x, y)
        self.put("S", float(x), float(y), float(side * self.s), float(soft))

    # -- controls --
    def button(self, r, label, enabled=True, primary=False, size=28, key=None, ink=False):
        x, y, w, h = r
        press = enabled and self.held and self.over(r)
        if primary:
            fill, edge, text = (BRASS_HOT if press else BRASS), (122, 84, 34), DARK
        elif ink:
            fill, edge, text = ((255, 250, 236) if press else PAPER), FADED, INK
        else:
            fill, edge, text = ((92, 60, 44) if press else (62, 39, 29)), (138, 100, 72), CREAM
        alpha = 255 if enabled else 95
        self.box((x, y + 3 * press, w, h), fill, 18, edge, 3, alpha)
        while self.width(label, "bold", size) > w - 20:
            size -= 1
        self.text(label, x + w / 2, y + h / 2 + 3 * press, "bold", size, text, "center", alpha)
        pressed = enabled and (self.clicked(r) or (key and self.take(key)))
        if pressed:
            self.on_tap()
        return bool(pressed)

    def toggle(self, x, y, on, enabled=True):
        """Switch centred on y, 100 wide; returns the new value."""
        alpha = 255 if enabled else 90
        self.box((x, y - 27, 100, 54), BRASS if on else (30, 72, 70), 27, (12, 40, 40), 3, alpha)
        self.box((x + (52 if on else 7), y - 20, 41, 40), CREAM if on else SOFT, 20, alpha=alpha)
        if enabled and self.clicked((x - 14, y - 40, 128, 80)):
            self.on_tap()
            return not on
        return on

    def field(self, r, text, hint=""):
        """A text box; the phone's own keyboard opens when it is tapped."""
        x, y, w, h = r
        self.box(r, (250, 243, 224), 10, PAPER_LINE, 3)
        self.text(self.fit(text or hint, "bold", 30, w - 32), x + 18, y + h / 2, "bold" if text else "ui", 30,
                  INK if text else FADED)
        return self.clicked(r)

    def ask(self, title, text, limit, then, secret=False):
        """secret: no capitals by themselves, nothing learned by the keyboard, and dots instead of letters."""
        self.waiting = then
        self.platform.ask(title, text, limit, secret)


class Sounds(A.Sounds):
    def __init__(self, settings, platform):
        self.settings, self.platform = settings, platform

    def play(self, name, volume=1.0):
        if self.settings.sound:
            self.platform.play(name, float(volume))
        if name in ("shake", "bust", "hot", "win", "slam"):
            self.platform.buzz(name != "shake")


class Emotes(emotes.Emotes):
    """Emojis on a phone. Android keeps the pictures and plays the sound."""
    BIG, TAG, MIDDLE = 330, 27, (W / 2, 480)
    ACROSS, ROWS = 4, 5

    def load(self, key):
        about = self.emojis.all[key]
        if about.digest not in self.frames:
            good = False
            try:
                good = self.emojis.here(key) and self.app.platform.emoji(f"emoji-{about.digest}", str(self.emojis.path(key, "sheet")))
                w, h = size_of(self.emojis.read(key)[0]) if good else (0, 0)
            except (OSError, KeyError, TypeError):
                w = h = 0
            self.frames[about.digest] = (w // about.size, h // about.size) if w and h else None
            if good and about.sound and self.length(key) <= 5:      # so that it starts at once; Android has no room for longer ones
                self.app.platform.ready(str(self.emojis.path(key, "sound")))
        return self.frames[about.digest]

    def ring(self, key):
        if self.app.settings.sound and self.emojis.all[key].sound:
            self.app.platform.sound(str(self.emojis.path(key, "sound")), .9)

    def draw(self, key, x, y, width, seconds=None):
        grid, about, ui = self.load(key), self.emojis.all[key], self.ui
        if grid:
            i = self.at(about, seconds)
            x, y = ui.pt(x, y)
            ui.put("E", float(x), float(y), float(width * ui.s), i % grid[0], i // grid[0], *grid, f"emoji-{about.digest}")

    @property
    def page_size(self):
        return W, self.ui.H

    def draw_picker(self):
        ui, all_ = self.ui, self.emojis.all
        keys, most = [key for key in self.emojis.mine if self.load(key)], self.ACROSS * self.ROWS
        pages = max(1, -(-len(keys) // most))
        self.page %= pages
        h = 260 + 160 * max(2, min(self.ROWS, -(-len(keys) // self.ACROSS)))
        y = ui.H - h - 20
        ui.paper((20, y, 680, h))
        ui.text("Emojis", 50, y + 66, "handb", 44, INK)
        if pages > 1 and ui.button((530, y + 32, 146, 68), "More", ink=True):
            self.page += 1
        for k, key in enumerate(keys[self.page * most:][:most]):
            r = (40 + 160 * (k % self.ACROSS), y + 120 + 160 * (k // self.ACROSS), 160, 156)
            if ui.held and ui.over(r):
                ui.box(r, GOLD, 16)
            self.draw(key, r[0] + 80, r[1] + 78, 142)
            if ui.clicked(r):
                ui.click = None
                self.close()
                self.send(key)
                return
        if ui.button((60, y + h - 108, 600, 86), "Close", primary=True, size=34, key=BACK) or ui.click and not ui.over((20, y, 680, h)):
            ui.click = None
            self.close()


class Die(A.Die):
    def draw(self, ui, selected):
        up = dice3d.screen_lift(self.z, self.side) + self.lift * 14
        height = max(0, self.z / self.side - .5) + self.lift * .25
        x, y = self.pos
        k = self.side / 82
        ui.shadow(x + (7 + height * 22) * k, y + (17 + height * 14) * k, self.side, min(5, height * 3.5))
        if selected:
            half = self.side * .77
            ui.box((x - half, y - half - 5, half * 2, half * 2), (32, 96, 90), 26, BRASS, 4)
        ui.die(x, y - up, self.side, self.r, *self.paint, self.dim)


# ---- the table ---------------------------------------------------------------------
class Upright:
    """How a table looks on a phone. Goes in front of Table or FreeRoll."""
    SIDE, KEPT = 120, 74

    @property
    def EMOJI(self):
        return 614, self.ui.H - 206, 76, 78

    def layout(self):
        """(tray, top and bottom of the open felt)."""
        top = 24 + self.bar_height
        tray = (16, top, W - 32, self.ui.H - 330 - top)
        return tray, top + 122, top + tray[3] - 82

    @property
    def bar_height(self):
        return 100 if len(self.game.players) <= 3 else 180

    def new_die(self):
        return Die(self.SIDE, (560, self.ui.H + 120))

    def spots(self, n):
        _, y0, y1 = self.layout()
        row = (y1 - y0) / 3
        wobble = max(0, min(34, (row - 172) / 2))
        cells = [(W / 2 + 165 * c, y0 + row * (r + .5)) for r in range(3) for c in (-1, 1)]
        return [(x + random.uniform(-52, 52), y + random.uniform(-wobble, wobble))
                for x, y in random.sample(cells, n)]

    def rail_spot(self, k):
        return (W / 2 + 104 * (k - 2.5), self.layout()[0][1] + 62), self.KEPT

    def off_spot(self, i):
        n = len(self.game.players)
        _, y0, y1 = self.layout()
        across = n if n <= 3 else 3
        row, rows = i // across, (n + across - 1) // across
        here = min(across, n - row * across)
        return (W / 2 + (i % across - (here - 1) / 2) * 212,
                (y0 + y1) / 2 - 50 + (row - (rows - 1) / 2) * 210)

    @property
    def middle(self):
        _, y0, y1 = self.layout()
        return W / 2, (y0 + y1) / 2

    def reach(self):
        """A finger can shake them as well, starting anywhere on the felt but on a die."""
        ui, (tray, y0, y1) = self.ui, self.layout()
        if not (ui.down and ui.over((tray[0], y0, tray[2], y1 - y0))) or self.hand:
            return
        half = self.SIDE * .7
        if self.mode != "choose" or not any(ui.over((x - half, y - half, 2 * half, 2 * half))
                                            for x, y in (self.dice[i].pos for i in self.game.active)):
            self.take_up(ui.mouse)

    def draw(self):
        ui = self.ui
        tray, _, _ = self.layout()
        ui.wood()
        ui.tray(tray)
        ui.box((36, tray[1] + 18, W - 72, 92), FELT_DARK, 16, (12, 46, 45), 3)
        for k in range(6):
            x, y = self.rail_spot(k)[0]
            ui.box((x - 40, y - 38, 80, 80), (19, 66, 63), 12)
        off = self.seat is None and (self.mode.startswith("off") or self.mode == "busy")
        if off:
            self.draw_roll_off()
        self.draw_bar()
        if self.mode != "over":
            self.draw_controls()
        self.reach()
        self.draw_dice()
        self.draw_banner()

    def draw_roll_off(self):
        ui, players = self.ui, self.game.players
        for i, p in enumerate(players):
            x, y = self.off_spot(i)
            live = i in self.contenders or self.mode in ("off_roll", "busy")
            ui.text(ui.fit(p.name, "bold", 28, 200), x, y + 106, "bold", 28,
                    BRASS if i == self.thrower else CREAM if live else (110, 150, 146), "center")
        y = self.layout()[2] + 36
        if self.mode == "off_won":
            ui.text(ui.fit(f"{players[self.contenders[0]].name} goes first", "display", 46, 640), W / 2, y,
                    "display", 46, BRASS, "center")
        elif self.mode == "off_wait" and self.off_rolls:
            ui.text("Tie for highest. They roll again.", W / 2, y, "display", 36, CREAM, "center")

    def cards(self):
        """(name, value, on turn, share of 10,000) for the strip at the top."""
        return [(p.name, f"{p.total:,}", i == self.seat, min(1, p.total / WINNING_SCORE))
                for i, p in enumerate(self.game.players)]

    def draw_bar(self):
        ui, cards = self.ui, self.cards()
        across = len(cards) if len(cards) <= 3 else 3
        tall_bar, all_w = self.bar_height - 2 if len(cards) > 3 else 100, 494 if self.app.talks else 590
        w, h = all_w / across, 100 if len(cards) <= 3 else 86
        for i, (name, value, active, share) in enumerate(cards):
            x, y = 16 + w * (i % across), 12 + 92 * (i // across)
            ui.box((x, y, w - 8, h), GOLD if active else PAPER, 12, BRASS if active else None, 4)
            size = (28 if self.app.talks else 34) if across == 3 else 40
            tall = h > 90
            ui.text(ui.fit(name, "hand", 24, w - 30), x + 12, y + (28 if tall else 23), "hand", 24, INK)
            ui.text(value, x + w - 20, y + (64 if tall else 55), "handb", size, INK, "midright")
            if share:
                ui.line(x + 12, y + h - 8, x + 12 + (w - 32) * share, y + h - 8, RED if share == 1 else INK, 4)
        if ui.clicked((16, 12, all_w, self.bar_height)):
            self.app.sounds.play("tap")
            self.app.overlay = "pad"
        if self.app.talks:
            new = self.app.line.news
            if ui.button((518, 12, 90, tall_bar), f"Chat {new}" if new else "Chat", primary=bool(new), size=27):
                self.app.overlay, self.kick = "chat", None
        if ui.button((614, 12, 90, tall_bar), ""):
            self.app.overlay = "menu"
        mid = 12 + tall_bar / 2
        for k in (-1, 0, 1):
            ui.line(638, mid + 15 * k, 680, mid + 15 * k, CREAM, 5)

    def draw_parts(self, found):
        ui, y = self.ui, self.layout()[2] + 14
        parts = "  +  ".join(f"{label} = {points:,}" for label, points in found.parts)
        size = 28
        while ui.width(parts, "bold", size) > 600:
            size -= 1
        w = ui.width(parts, "bold", size) + 40
        ui.box(((W - w) / 2, y, w, 52), FELT_DARK, 26)
        ui.text(parts, W / 2, y + 26, "bold", size, CREAM, "center")

    def status(self, title, hint, label, value):
        """Whose turn it is, and what the turn is worth so far."""
        ui, y = self.ui, self.ui.H - 306
        number = f"{value:,}"
        room = 660 - ui.width(number, "display", 76)
        ui.text(ui.fit(title, "display", 42, room), 30, y + 26, "display", 42)
        ui.text(ui.fit(hint, "ui", 27, room), 30, y + 70, "ui", 27, SOFT)
        ui.text(number, 690, y + 28, "display", 76, BRASS if value else SOFT, "midright")
        ui.text(label, 690, y + 76, "ui", 24, SOFT, "midright")

    def helpers(self, choosing):
        """Best pick and, when there is one, the straight. True if that was taken."""
        ui, y = self.ui, self.ui.H - 206
        chance, room = self.game.straight_chance() if choosing else None, 86 if ui.emotes else 0
        if chance and ui.button((258, y, 432 - room, 78), f"Go for the straight: {chance[1]} or bust", size=27):
            self.do("chase")
            return True
        if ui.button((30, y, 214 if chance else 660 - room, 78), "Best pick", choosing):
            self.pick_best()
        return False

    def draw_controls(self):
        ui, game = self.ui, self.game
        y = ui.H - 116
        if self.seat is None:
            ui.text("Who goes first?", 30, ui.H - 280, "display", 46)
            text, mine = self.off_say()
            ui.text(ui.fit(text, "bold" if mine else "ui", 28, 660), 30, ui.H - 224, "bold" if mine else "ui", 28, BRASS if mine else SOFT)
            if mine:
                ui.text("Shake the phone, or tap the button.", 30, ui.H - 172, "ui", 27, SOFT)
            if ui.button((30, y, 660, 100), "Roll your die", mine, True, 38):
                self.throw_mine()
            return
        player = game.players[self.seat]
        choosing = self.mode == "choose" and self.human and not self.asked
        if choosing:
            self.pick_by_hand()
        found = game.score_of(self.selected) if self.selected and self.mode == "choose" else None
        turn = game.turn_points + (found.points if found else 0) if game.current == self.seat else 0
        may_bank = choosing and found and game.can_bank(turn)
        final = game.final_by is not None
        hint = ""
        if self.mode == "ready" and self.human:
            hint = f"Final round, beat {game.leader_total:,}" if final else "Shake the phone, or tap Roll"
        elif choosing:
            if not self.selected:
                hint = "Tap the dice to keep"
            elif not found:
                hint = "Every die you keep has to score"
            elif not may_bank:
                hint = f"Need {game.rules.opening_min:,} to get on the board"
            elif final and player.total + turn < game.leader_total:
                hint = f"{game.leader_total - player.total - turn:,} short of the lead"
            else:
                hint = "Roll on, or bank it"
        elif player.cpu:
            hint = f"{game.rules.level.title()} computer is playing"
        elif not self.human:
            away = self.wire and not self.wire.players[self.seat][4]
            hint = f"{player.name} is away" if away else f"Waiting for {player.name}"
        self.status(f"{player.name}’s turn", hint, "this turn", turn)
        if found:
            self.draw_parts(found)
        if self.helpers(choosing):
            return
        left = len(game.active) - len(self.selected) or 6
        ready = self.mode == "ready" and self.human and not self.asked
        roll = ui.button((30, y, 322, 100), f"Roll {left if choosing and found else len(game.active)}",
                         bool(ready or choosing and found), True, 38)
        bank = ui.button((368, y, 322, 100), f"Bank {turn:,}" if may_bank else "Bank", bool(may_bank), True, 38)
        if roll:
            self.do("roll") if ready else self.do("keep", self.selected)
        elif bank:
            self.do("bank", self.selected)

    def draw_banner(self):
        ui = self.ui
        _, y0, y1 = self.layout()
        if self.toast:
            text, age = self.toast
            a = int(255 * max(0, min(1, age / .2, (3 - age) / .4)))
            size = 28
            while size > 22 and ui.width(text, "bold", size) > 600:
                size -= 1
            text = ui.fit(text, "bold", size, 610)
            w = ui.width(text, "bold", size) + 50
            ui.box(((W - w) / 2, y0 + 4, w, 60), BRASS, 30, (122, 84, 34), 3, a)
            ui.text(text, W / 2, y0 + 34, "bold", size, DARK, "center", a)
        if self.banner:
            text, sub, age, total, color = self.banner
            a = max(0, min(1, age / .15, (total - age) / .25))
            mid = (y0 + y1) / 2
            ui.box((30, mid - 105, W - 60, 210), (12, 30, 30), 0, alpha=int(225 * a))
            ui.text(text, W / 2, mid - 26 + 12 * (1 - a), "display", 88, color, "center", int(255 * a))
            size = 30
            while ui.width(sub, "ui", size) > 640:
                size -= 1
            ui.text(sub, W / 2, mid + 58, "ui", size, CREAM, "center", int(255 * a))

    # -- overlays --
    def draw_result(self, dt):
        ui, show = self.ui, self.podium
        show.draw(dt, self.news)
        if not show.done:
            if self.app.any_press():
                show.skip()
        elif ui.button((30, ui.H - 106, 325, 80), self.after_label, key=BACK):
            self.after_game()
        elif ui.button((365, ui.H - 106, 325, 80), "Records"):
            self.app.show_records()
        elif not self.decides:
            ui.text(f"Waiting for {self.wire.runner}…", W / 2, ui.H - 160, "ui", 30, SOFT, "center")
        elif ui.button((30, ui.H - 208, 660, 88), "Play again", primary=True, size=36):
            self.play_again()

    def draw_pad(self):
        """The whole score pad, worked as sums, over the table."""
        ui, game = self.ui, self.game
        n, h = len(game.players), ui.H - 60
        ui.paper((20, 30, 680, h))
        ui.text("Score", 50, 90, "handb", 46, INK)
        final = game.final_by is not None
        ui.text(f"final round, beat {game.leader_total:,}" if final else "first to 10,000", 670, 94, "hand", 26,
                RED if final else FADED, "midright")
        col, size = 640 / n, (34, 34, 34, 34, 30, 26, 22)[n]
        pitch, top = size + 12, 210
        rows = int((h - 110 - top) // pitch)
        for i, p in enumerate(game.players):
            cx = 40 + col * (i + .5)
            ui.text(ui.fit(p.name, "handb", min(28, size), col - 10), cx, 156, "handb", min(28, size), INK, "center")
            if i:
                ui.line(cx - col / 2, 136, cx - col / 2, top + rows * pitch, PAPER_LINE, 2)
            shown = self.pad_lines(p)[-rows:]
            if shown and shown[0][0] == "add":      # its first number has scrolled off
                shown = shown[1:]
            last = max((k for k, line in enumerate(shown) if line[0] == "total"), default=-1)
            half = ui.width("+ 1,000", "hand", size) / 2
            for k, (kind, text) in enumerate(shown):
                cy = top + pitch * (k + .5)
                if kind == "bust":
                    if ui.width(text, "hand", size - 3) > col - 10:
                        text = text.removeprefix("bust ")
                    ui.text(text, cx, cy, "hand", size - 3, RED, "center")
                    continue
                ui.text(text, cx + half, cy, "handb" if k == last else "hand", size,
                        INK if kind == "add" or k == last else FADED, "midright")
                if k and shown[k - 1][0] == "add":
                    ui.line(cx - half, cy - pitch / 2, cx + half, cy - pitch / 2, INK, 2)
        ui.line(40, 186, 680, 186, PAPER_LINE, 3)


class Table(Upright, A.Table):
    pass


class FreeRoll(Upright, A.FreeRoll):
    bar_height = 100

    def cards(self):
        ever = self.app.records.value("free")
        return [("Runs", f"{self.runs:,}", False, 0),
                ("Average", f"{round(self.sum / self.runs):,}" if self.runs else "–", False, 0),
                ("Best ever", f"{ever:,}" if ever else "–", False, 0)]

    def draw_controls(self):
        ui, game = self.ui, self.game
        choosing = self.mode == "choose"
        if choosing:
            self.pick_by_hand()
        found = game.score_of(self.selected) if self.selected and choosing else None
        ready = self.mode == "ready"
        hint = ("Shake the phone, or tap Roll" if ready else "" if not choosing else "Tap the dice to keep"
                if not self.selected else "Roll on" if found else "Every die you keep has to score")
        self.status("Free roll", hint, "this run", game.turn_points + (found.points if found else 0))
        if found:
            self.draw_parts(found)
        if self.helpers(choosing):
            return
        left = len(game.active) - len(self.selected) or 6
        if ui.button((30, ui.H - 116, 660, 100), f"Roll {left if found else len(game.active)}",
                     bool(ready or found), True, 38):
            self.do("roll") if ready else self.do("keep", self.selected)

    def draw_pad(self):
        ui = self.ui
        ui.paper((20, 30, 680, ui.H - 60))
        ui.text("Best runs this time", 50, 96, "handb", 44, INK)
        ui.line(50, 140, 670, 140, PAPER_LINE, 3)
        if not self.top:
            ui.text("Nothing yet. A run counts once it busts.", 50, 200, "hand", 28, FADED)
        for i, (points, rolls) in enumerate(self.top):
            cy = 190 + 76 * i
            ui.text(f"{i + 1}.", 50, cy, "hand", 30, FADED)
            ui.text(f"{rolls} roll{'s' if rolls > 1 else ''}", 120, cy, "hand", 30, FADED)
            ui.text(f"{points:,}", 670, cy, "handb" if i == 0 else "hand", 38, INK, "midright")


# ---- setup -----------------------------------------------------------------------------
class Home(home.Home):
    def tiles(self):
        return self.spread(1 if len(self.choices) <= 2 else 2, 20, 142, 680, self.ui.H - 472, 16)

    def draw(self):
        ui, app, cfg = self.ui, self.app, self.app.settings
        ui.wood()
        ui.text("Pick a game", 34, 76, "display", 76)
        release = app.updater.release
        if release:
            if ui.button((450, 36, 250, 76), f"Update to {release[0]}", size=26):
                app.overlay = "update"
        else:
            ui.text(f"v{VERSION}", 686, 80, "ui", 24, SOFT, "midright")
        for choice, r in self.tiles():
            ui.banner(choice.key, r, choice.name)
            if ui.held and ui.over(r):
                ui.box(r, BRASS, 14, alpha=60)
            if ui.clicked(r):
                ui.on_tap()
                self.open(choice)
                return
        y = ui.H - 312
        ui.paper((20, y, 680, 186))
        ui.text(ui.fit(self.status, "ui", 27, 620), 50, y + 46, "ui", 27, INK)
        if ui.button((50, y + 80, 620, 86), "Play online", True, True, 36):
            cfg.save()
            app.go_lobby()
        elif ui.button((20, ui.H - 104, 333, 80), "Rewards", size=28):
            app.go_rewards()
        elif ui.button((367, ui.H - 104, 333, 80), f"Sound: {'on' if cfg.sound else 'off'}", size=28):
            cfg.sound = not cfg.sound
            cfg.save()


class PhonePicker:
    """The sheet for colors on a phone. Goes in front of the PC's."""
    def more_paint(self, player, y):
        pass

    def draw_picker(self, dt):
        ui, player = self.ui, self.painted
        y = max(20, ui.H / 2 - 610)
        ui.paper((30, y, 660, 1220))
        ui.text(ui.fit(self.painting, "handb", 44, 600), 60, y + 70, "handb", 44, INK)
        ui.box((60, y + 122, 290, 290), (24, 84, 80), 18, (46, 27, 19), 5)
        self.turn += dt
        self.show_painted(player, y)
        for k, (part, label) in enumerate(self.PAINT):
            on, top = self.part == part, 122 + 102 * k
            if ui.button((374, y + top, 286, 84), label, primary=on, ink=not on, size=32):
                self.show_part(part)
        if contrast(player[2], player[3]) < 1.8:
            ui.text("Hard to see!", 204, y + 388, "bold", 27, BRASS, "center")
        for i, color in enumerate(SWATCHES):
            r = (60 + 122 * (i % 5), y + 440 + 96 * (i // 5), 110, 82)
            chosen = player[self.part] == color
            ui.box(r, color, 12, INK if chosen else (170, 160, 140), 7 if chosen else 2)
            if ui.clicked(r):
                self.app.sounds.play("tap")
                self.set_color(color)
                self.show_part(self.part)
        x, w = 240, 410
        for k, label in enumerate(("Hue", "Strength", "Brightness")):
            cy = y + 690 + 96 * k
            ui.text(label, 60, cy, "ui", 30, INK)
            for step in range(28):
                shade = list(self.hsv)
                shade[k] = step / 27
                if k == 0:
                    shade[1:] = 1, .9       # show the hues even while the color is gray
                ui.box((x + step * w / 28, cy - 16, w / 28 + 1, 32), [255 * v for v in colorsys.hsv_to_rgb(*shade)], 0)
            grab = (x - 24, cy - 46, w + 48, 92)
            if ui.down and ui.over(grab):
                self.drag = k
            if self.drag == k and ui.held:
                self.hsv[k] = max(0.0, min(1.0, (ui.mouse[0] - x) / w))
                self.set_color(round(255 * v) for v in colorsys.hsv_to_rgb(*self.hsv))
            ui.clicked(grab)                # a tap here must not reach anything else
            ui.box((x + w * self.hsv[k] - 14, cy - 30, 28, 60), CREAM, 12, INK, 4)
        if not ui.held:
            self.drag = None
        self.more_paint(player, y)
        if ui.button((368, y + 978, 292, 84), "Classic ivory", ink=True):
            player[2:] = self.CLASSIC
            self.show_part(self.part)
        if ui.button((60, y + 1092, 600, 94), "Done", primary=True, size=36, key=BACK):
            self.app.overlay = None
            self.app.settings.save()


class Setup(PhonePicker, A.Setup):
    tab = "players"

    def draw(self):
        ui, app, cfg = self.ui, self.app, self.app.settings
        ui.wood()
        ui.text("10,000", 34, 78, "display", 100)
        ui.text("Six dice. Push your luck.", 36, 146, "ui", 28, SOFT)
        ui.text(f"v{VERSION}", 686, 146, "ui", 24, SOFT, "midright")
        bottom = ui.H - 246
        if self.tab == "players":
            ui.paper((20, 276, 680, bottom - 276))
        else:
            ui.tray((20, 276, 680, bottom - 276))
        for k, (tab, label) in enumerate((("players", "Players"), ("rules", "Computers & rules"))):
            if ui.button((20 + 344 * k, 186, 336, 76), label, primary=self.tab == tab, size=30) and tab != self.tab:
                self.tab = tab
                return
        self.draw_players(ui, cfg) if self.tab == "players" else self.draw_rules(ui, cfg)
        y = ui.H - 226
        if ui.button((20, y, 150, 84), "Back", key=BACK, size=27):
            cfg.save()
            app.go_home()
        elif ui.button((182, y, 150, 84), "Free roll", size=27):
            cfg.save()
            app.scene = FreeRoll(app)
        elif ui.button((344, y, 194, 84), app.online_label, size=27):
            cfg.game = "dice"
            cfg.save()
            app.go_lobby()
        elif ui.button((550, y, 150, 84), "Records", size=27):
            app.show_records()
        elif ui.button((20, ui.H - 122, 680, 104), "Start game", True, True, 40):
            cfg.save()
            app.go_table()

    def draw_players(self, ui, cfg):
        remove = None
        for i, ((name, cpu, body, pips), skin) in enumerate(zip(cfg.players, cfg.wearing)):
            y = 344 + 102 * i
            if ui.button((38, y - 39, 84, 78), "", ink=True):
                self.edit(i)
            ui.die(80, y, 46, dice3d.FACE_UP[5], body, pips, skin)
            if ui.field((134, y - 39, 280, 78), name, f"Player {i + 1}"):
                def rename(text, player=cfg.players[i]):
                    player[0] = "".join(c for c in text if c.isprintable()).strip()[:12]
                    cfg.save()
                ui.ask("Name", name, 12, rename)
            if ui.button((426, y - 39, 170, 78), "Computer" if cpu else "Person", size=27, ink=True):
                cfg.players[i][1] = not cpu
            if ui.button((608, y - 39, 74, 78), "×", len(cfg.players) > 2, size=38, ink=True):
                remove = i
        if remove is not None:
            cfg.players.pop(remove)
        n = len(cfg.players)
        if n < MAX_PLAYERS and ui.button((134, 305 + 102 * n, 280, 78), "Add player", ink=True):
            taken = {p[0] for p in cfg.players}
            name = next(f"Player {k}" for k in (n + 1, *range(1, 9)) if f"Player {k}" not in taken)
            cfg.players.append(A.seat(name))

    def draw_rules(self, ui, cfg):
        rules = cfg.rules
        ui.text("Computers", 52, 332, "display", 40)
        for k, level in enumerate(ai.STYLES):
            if ui.button((260 + 138 * k, 296, 130, 72), level.title(), primary=rules.level == level, size=27):
                cfg.set_rule(level=level)
        ui.text(ai.STYLES[rules.level], 52, 394, "ui", 25, PALE)
        ui.line(52, 422, 668, 422, (44, 112, 106), 3)
        ui.text("Use house rules", 52, 462, "display", 40)
        house = ui.toggle(568, 462, rules.house)
        if house != rules.house:
            cfg.set_rule(house=house)
        ui.line(52, 500, 668, 500, (44, 112, 106), 3)
        alpha = 255 if rules.house else 95
        pitch = min(96, (ui.H - 246 - 512) / 7)
        for k, (name, label, detail) in enumerate(self.ROWS):
            y, on = 504 + pitch * (k + .5), getattr(rules, name)
            ui.text(label, 52, y - 16, "bold", 28, CREAM, alpha=alpha)
            ui.text(detail, 52, y + 18, "ui", 24, PALE, alpha=alpha)
            if name == "opening":
                able, points = rules.house and on, rules.opening_score
                if ui.button((334, y - 34, 68, 68), "−", able and points > 50, size=36):
                    cfg.set_rule(opening_score=points - 50)
                ui.text(f"{points:,}", 443, y, "bold", 30, CREAM, "center", 255 if able else 95)
                if ui.button((484, y - 34, 68, 68), "+", able and points < 2000, size=36):
                    cfg.set_rule(opening_score=points + 50)
            new = ui.toggle(568, y, on, rules.house)
            if new != on:
                cfg.set_rule(**{name: new})

    def show_painted(self, player, y):
        ui, cfg = self.ui, self.app.settings
        r = dice3d.mul(dice3d.rot((0, 0, 1), self.turn * .7), dice3d.rot((1, .35, 0), self.turn * .9 + .4))
        ui.shadow(226, y + 298, 140, 2)
        ui.die(204, y + 260, 140, r, player[2], player[3], cfg.wearing[self.editing])

    def more_paint(self, player, y):
        ui, cfg = self.ui, self.app.settings
        if player is cfg.me and cfg.wear and ui.button((374, y + 326, 286, 84), f"Picture: {cfg.skin_name}", ink=True, size=30):
            cfg.next_skin()
        if ui.button((60, y + 978, 292, 84), "Use for everyone", ink=True):
            for p in cfg.players:
                p[2:] = player[2:]


# ---- Rummy -------------------------------------------------------------------------------
class CardOptions:
    """Points, level and a house rule."""
    POINTS, RULE = (100, 300, 500, 1000), ("sudden", "Sudden death", "House rule: a tie is settled by one card each.")
    WORDS, LEVELS = rummy_table.LEVELS, rummy_ai.LEVELS

    def draw_choices(self, top, cfg):
        """On a tray, from top down; 560 high."""
        ui = self.ui
        ui.tray((20, top, 680, 560))
        ui.text("Play to", 50, top + 54, "display", 38)
        if ui.field((196, top + 20, 190, 68), f"{cfg['target']}"):
            def then(typed):
                digits = "".join(ch for ch in typed if ch.isdecimal() and ch.isascii())[:6]
                if digits:
                    self.set_target(int(digits))
            ui.ask("Play to how many points?", "", 6, then)
        ui.text("points", 404, top + 54, "ui", 28)
        for k, points in enumerate(self.POINTS):
            if ui.button((44 + 160 * k, top + 106, 152, 72), f"{points:,}", primary=cfg["target"] == points, size=29):
                self.set_target(points)
        ui.line(50, top + 200, 670, top + 200, (44, 112, 106), 3)
        ui.text("Computer players", 50, top + 238, "display", 38)
        for k, (level, words) in enumerate(self.WORDS):
            if ui.button((44 + 214 * k, top + 272, 204, 72), self.LEVELS[level].name, primary=cfg["level"] == level, size=29):
                cfg["level"] = level
            if cfg["level"] == level:
                for i, line in enumerate(ui.wrap(words, "ui", 25, 620)[:2]):
                    ui.text(line, 50, top + 370 + 30 * i, "ui", 25, PALE)
        ui.line(50, top + 426, 670, top + 426, (44, 112, 106), 3)
        key, title, words = self.RULE
        ui.text(title, 50, top + 466, "display", 38)
        ui.text(words, 50, top + 510, "ui", 25, PALE)
        cfg[key] = ui.toggle(568, top + 474, cfg[key])


class RummyOptions(CardOptions, rummy_table.RummyOptions):
    def draw_options(self, top):
        self.draw_choices(top, self.app.settings.rummy)


class CardSetup:
    """How the setup of a card game looks on a phone. Goes in front of the PC's."""
    def draw(self):
        ui, app, cfg = self.ui, self.app, self.cfg
        ui.wood()
        size = 84
        while ui.width(self.TITLE, "display", size) > 350:
            size -= 2
        ui.text(self.TITLE, 34, 74, "display", size)
        if ui.button((560, 36, 140, 72), "Rules", size=28):
            app.overlay = "scoring"
        if ui.button((396, 36, 154, 72), "Records", size=28):
            app.show_records()
        players = self.players
        pitch = min(64, (ui.H - 956) / 6)
        page = 134 + 100 + 6 * pitch
        ui.paper((20, 134, 680, page - 134))
        ui.text("Players", 50, 184, "handb", 36, INK)
        if self.LEAST == self.MOST:                 # always as many as there are
            pass
        elif ui.button((250, 154, 260, 60), "Add computer", len(players) < self.most, ink=True, size=27):
            cfg["computers"] = len(players)
        elif ui.button((522, 154, 154, 60), "Remove", len(players) > 2, ink=True, size=27):
            cfg["computers"] = len(players) - 2
        for i, name in enumerate(players):
            y = 230 + pitch * (i + .5)
            ui.text(name, 50, y, "handb", 30, INK)
            if not (i == 0 and self.draw_mine(y)):
                ui.text(self.FIRST if i == 0 else self.role(i), 670, y, "ui", 25, FADED, "midright")
            ui.line(44, y + pitch / 2 - 2, 676, y + pitch / 2 - 2, PAPER_LINE, 2)
        self.draw_options(page + 22)
        if ui.button((20, ui.H - 122, 150, 96), "Back", key=BACK, size=30):
            app.settings.save()
            app.go_home()
        elif ui.button((182, ui.H - 122, 206, 96), app.online_label, size=28):
            app.settings.game = self.KEY
            app.settings.save()
            app.go_lobby()
        elif ui.button((400, ui.H - 122, 300, 96), self.start_label, self.ready, True, 36):
            app.settings.save()
            self.start(players)

    def draw_mine(self, y):
        if self.app.settings.hold:
            self.draw_back(632, y - 27, 38, (330, y - 28, 290, 56), 25)
        return bool(self.app.settings.hold)

    def show_back(self, x, y, w, back):
        self.ui.card(x, y, w, None, back=back)


class RummySetup(RummyOptions, CardSetup, rummy_table.RummySetup):
    FIRST = "you, and you deal first"

    def table(self, players):
        cfg = self.cfg
        return RummyTable(self.app, players, cfg["target"], level=cfg["level"], sudden=cfg["sudden"])

    def draw_help(self):
        draw_help(self.app)


def draw_help(app, title="Rummy", help_text=tuple(rummy_table.HELP_TEXT)):
    ui = app.ui
    lines = [(i, line) for i, text in enumerate(help_text) for line in ui.wrap(text, "ui", 26, 600)]
    pitch = min(37, (ui.H - 220) / (len(lines) + .3 * lines[-1][0]))
    h = 200 + pitch * (len(lines) + .3 * lines[-1][0])
    y = (ui.H - h) / 2
    ui.paper((30, y, 660, h))
    ui.text(title, 60, y + 56, "handb", 44, INK)
    for k, (i, line) in enumerate(lines):
        ui.text(line, 60, y + 104 + pitch * (k + .3 * i), "ui", min(26, pitch * .75), INK)
    app.close_button("Back", y + h - 100)


class Cards:
    """What the card tables on a phone share. Goes in front of the PC's."""
    @property
    def shown_keys(self):
        """How many keys there are in the top row, next to the menu."""
        return 1 + bool(self.app.talks)

    @property
    def pitch(self):
        """How far apart those are. They make room for the emojis."""
        return min(124, (394 - 78 * bool(self.ui.emotes)) / self.shown_keys)

    @property
    def EMOJI(self):
        return 604 - self.pitch * self.shown_keys - 78, 14, 72, 72

    def paint_card(self, card, glow=None):
        s, ui = self.sprites[card], self.ui
        if glow:
            ui.box((s.x - 5, s.y - 5, s.w + 10, s.w * rummy_table.TALL + 10), glow, 12)
        ui.card(s.x, s.y, s.w, self.face_of(card, s), 1.0 if s.face in (0, 1) else max(.03, abs(2 * s.face - 1)), back=s.back)

    def draw_podium(self, dt):
        ui, show = self.ui, self.podium
        show.draw(dt, self.praise)
        if not show.done:
            if self.app.any_press():
                show.skip()
        elif ui.button((30, ui.H - 106, 236, 80), self.leave_label, key=BACK, size=26):
            self.leave_result()
        elif ui.button((276, ui.H - 106, 202, 80), self.LAST, size=26):
            self.details = True
        elif ui.button((488, ui.H - 106, 202, 80), "Records", size=26):
            self.app.show_records()
        elif not self.decides:
            ui.text(ui.fit(f"Waiting for {self.wire.runner}…", "ui", 30, 660), W / 2, ui.H - 160, "ui", 30, SOFT, "center")
        elif ui.button((30, ui.H - 208, 660, 88), "Play again", primary=True, size=36):
            self.play_again()


class RummyTable(Cards, rummy_table.RummyTable):
    """The Rummy table on a phone. A finger is less exact than a mouse, so on the path one first
    points at a card, by tapping or sliding, and then takes it with a button."""
    MID, BIG = 84, 110
    HELD = 30, 14, 120
    HEAD, POT = 72, (84, 76, 68, 61, 55, 49, 44, 39, 34, 30)
    aim = None                          # the card of the path that was pointed at

    @property
    def shown_keys(self):
        return 2 + bool(self.app.talks)

    # -- where things are --
    @property
    def felt_end(self):
        return self.ui.H - 432

    @property
    def path_top(self):
        return self.felt_end - 196

    @property
    def DECK(self):
        return 40, self.path_top + 20

    def regions(self):
        n = len(self.game.names)
        across = 1 if n <= 3 else 2
        rows = -(-n // across)
        top = 112
        w, h = 652 / across, (self.path_top - top) / rows
        return {(self.ME + 1 + i) % n: (34 + w * (i % across) + 3, top + h * (i // across) + 3, w - 6, h - 6) for i in range(n)}

    def path_spots(self):
        n, x0, room = len(self.game.path), 150, 530
        first = n if n <= 12 else -(-n // 2)
        step = min(46, (room - self.MID) / max(1, first - 1))
        up = 20 if n <= 12 else 4
        return [(i, x0 + step * (i % first), self.path_top + up + 58 * (i // first)) for i in range(n)]

    def hand_spots(self):
        cards, spots = self.sorted_hand(), []
        rows = [cards] if len(cards) <= 9 else [cards[:-(-len(cards) // 2)], cards[-(-len(cards) // 2):]]
        for k, row in enumerate(rows):
            step = min(self.BIG + 4, (680 - self.BIG) / max(1, len(row) - 1))
            x0 = 360 - (self.BIG + step * (len(row) - 1)) / 2
            y = self.ui.H - 336 + (36 if len(rows) == 1 else 62 * k)
            spots += [(c, x0 + step * i, y - (16 if c in self.selected else 0)) for i, c in enumerate(row)]
        return spots

    # -- drawing --
    def pointed(self):
        """Where in the path I am about to pick up, if I may: what I pointed at, or else the top card."""
        game = self.game
        if not (self.mine and game.phase == R.DRAW and game.path):
            self.aim = None
            return None
        i = game.path.index(self.aim) if self.aim in game.path else len(game.path) - 1
        return i if game.can_take(i) else None

    def draw(self):
        ui, game = self.ui, self.game
        ui.wood()
        ui.text("Rummy", 24, 52, "display", 46 if ui.emotes else 54)
        ui.tray((14, 96, 692, self.felt_end - 96))
        for p, r in self.regions().items():
            now = p == game.current and game.phase != R.OVER
            ui.box(r, FELT_DARK, 14, BRASS if now else (12, 46, 45), 3)
            hand = 14 * len(game.hands[p]) + 40 if p != self.ME else 0
            ui.text(ui.fit(self.name(p), "bold", 27, r[2] - 24 - hand), r[0] + 14, r[1] + 22, "bold", 27, BRASS if now else CREAM)
            ui.text(ui.fit(f"{game.totals[p]:,} · {self.standing(p)}", "ui", 23, r[2] - 24), r[0] + 14, r[1] + 53, "ui", 23, PALE)
        for x, y in (self.DECK, (150, self.path_top + 20)):
            ui.box((x - 4, y - 4, self.MID + 8, self.MID * rummy_table.TALL + 8), (19, 66, 63), 12)
        at = self.under_mouse(self.path_spots(), self.MID)
        if at is not None and ui.held and self.mine and game.phase == R.DRAW and game.can_take(at):
            self.aim = game.path[at]
        self.lifted = self.pointed()
        where, over = self.draw_cards()
        x, y = self.DECK[0] + self.MID / 2, self.DECK[1] + self.MID * .7
        ui.box((x - 28, y - 21, 56, 42), FELT_DARK, 21)
        ui.text(f"{len(game.deck)}", x, y, "bold", 27, CREAM, "center")
        self.draw_controls(where, at, over)

    def draw_controls(self, where, at, over):
        ui, game = self.ui, self.game
        if self.toast:
            text = ui.fit(self.toast[0], "bold", 27, 620)
            w = ui.width(text, "bold", 27) + 50
            y = self.path_top - 76
            ui.box(((W - w) / 2, y, w, 60), BRASS, 30, (122, 84, 34), 3)
            ui.text(text, W / 2, y + 30, "bold", 27, DARK, "center")
        size, hint = 27, self.hint()
        while size > 20 and ui.width(hint, "bold", size) > 676:
            size -= 1
        ui.text(ui.fit(hint, "bold", size, 676), 24, ui.H - 406, "bold", size, BRASS if self.mine else SOFT)
        left = game.hands[self.ME] if self.ME >= 0 else []
        mine = f"{sum(map(R.value, left))} in hand" if left else ""
        ui.text(mine, 696, ui.H - 368, "ui", 24, SOFT, "midright")
        if self.news:
            ui.text(ui.fit("  ".join(self.news[-2:]), "ui", 24, 660 - ui.width(mine, "ui", 24)) if ui.width(
                "  ".join(self.news[-2:]), "ui", 24) < 660 - ui.width(mine, "ui", 24) else ui.fit(
                self.news[-1], "ui", 24, 660 - ui.width(mine, "ui", 24)), 24, ui.H - 368, "ui", 24, SOFT)
        if self.draw_choice() or self.draw_top():
            return
        if self.ME < 0:
            if ui.button((16, ui.H - 108, 688, 92), "Stop watching", size=32):
                self.quit_game()
            return
        if self.draw_buttons(where):
            return
        self.touch_cards(where, at, over)

    def draw_choice(self):
        """The selected cards could go to more than one place. True if one was chosen."""
        ui = self.ui
        if not self.choice:
            return False
        choice = self.choice[:4]
        rows = -(-len(choice) // 2)
        h = 90 + 92 * rows
        y = self.felt_end - h - 14
        ui.box((30, y, 660, h), PAPER, 16, FADED, 3)
        ui.text("Where should they go?", W / 2, y + 42, "bold", 30, INK, "center")
        for k, target in enumerate(choice):
            r = (50 + 314 * (k % 2), y + 78 + 92 * (k // 2), 304, 80)
            if ui.button(r, self.place_name(target), primary=True, size=27):
                self.lay(self.selected, target)
                return True
        if ui.clicked((30, y, 660, h)):
            return True
        return False

    def draw_top(self):
        ui, keys, new = self.ui, [("Scores", "pad"), ("By rank" if self.by_suit else "By suit", "sort")], 0
        if self.app.talks:
            new = self.app.line.news
            keys.append((f"Chat {new}" if new else "Chat", "chat"))
        x = 604 - self.pitch * len(keys)
        for k, (label, what) in enumerate(keys):
            if ui.button((x + self.pitch * k, 14, self.pitch - 6, 72), label, primary=what == "chat" and bool(new), size=26):
                self.kick = None
                if what == "sort":
                    self.by_suit = not self.by_suit
                else:
                    self.app.overlay = what
                return True
        pressed = ui.button((606, 14, 98, 72), "")
        for k in (-1, 0, 1):
            ui.line(634, 50 + 14 * k, 676, 50 + 14 * k, CREAM, 5)
        if pressed:
            self.app.overlay = "menu"
        return pressed

    def draw_buttons(self, where):
        ui, game, y = self.ui, self.game, self.ui.H - 108
        if ui.button((524, y, 180, 92), "Rummy!", bool(game.path) and game.phase != R.OVER, size=30):
            self.call(self.ME)
            return True
        if self.mine and game.phase == R.DRAW:
            if ui.button((16, y, 230, 92), "Draw" if game.deck else "Play on", True, True, 34):
                self.draw_card()
                return True
            i = self.lifted
            n = len(game.path) - (i or 0)
            what = "Pick up" if i is None else f"Take the {R.RANKS[R.rank(game.path[i])]}" if n == 1 else f"Pick up {n}"
            if ui.button((254, y, 262, 92), what, i is not None, True, 32):
                self.take(i)
                return True
            return False
        one = self.selected[0] if len(self.selected) == 1 else None
        if ui.button((16, y, 262, 92), "Lay down", bool(where), True, 34):
            if len(where) == 1:
                self.lay(self.selected, where[0])
            else:
                self.choice = where
            return True
        if ui.button((286, y, 230, 92), "Discard", bool(self.mine and one is not None and game.can_discard(one)), size=32):
            self.discard(one)
            return True
        return False

    def touch_cards(self, where, at, over):
        ui, game = self.ui, self.game
        if game.phase == R.OVER:
            return
        card = self.under_mouse(self.hand_spots(), self.BIG)
        if card is not None:
            if ui.clicked((0, 0, W, ui.H)):
                self.tap(card)
            return
        drawing = self.mine and game.phase == R.DRAW
        if drawing and ui.clicked((*self.DECK, self.MID, self.MID * rummy_table.TALL)):
            self.draw_card()
        elif at is not None and ui.clicked((0, self.path_top - 10, W, 200)):
            if drawing and game.can_take(at):
                self.sounds.play("pick")
                self.aim = game.path[at]
            elif drawing and game.floating:
                self.say("You are floating, so you draw from the deck.")
            elif drawing:
                self.say(f"You need a run with the {rummy_table.label(game.path[at])} to pick up there.")
            elif at == len(game.path) - 1:
                self.call(self.ME)
        elif over is not None and ui.click:
            target = next((t for t in where if t is not None and over in game.runs[t].cards), None)
            if target is not None:
                ui.click = None
                self.lay(self.selected, target)

    # -- overlays --
    def draw_pad(self):
        """The rounds so far."""
        ui, game = self.ui, self.game
        n, h = len(game.names), ui.H - 60
        ui.paper((20, 30, 680, h))
        ui.text("Rummy", 50, 90, "handb", 46, INK)
        ui.text(rummy_table.about(rummy_table.RummyRules(game.target, self.level.name.lower(), game.sudden)), 670, 94, "hand", 25, FADED, "midright")
        col, size = 640 / n, (34, 34, 34, 34, 31, 28, 25)[n]
        for i, name in enumerate(game.names):
            cx = 40 + col * (i + 1) - 12
            ui.text(ui.fit(self.name(i), "handb", 27, col - 16), cx, 156, "handb", 27, INK, "midright")
            ui.text(f"{game.totals[i]:,}", cx, 212, "handb", size + 4, RED if game.totals[i] < 0 else INK, "midright")
        ui.line(40, 184, 680, 184, PAPER_LINE, 3)
        ui.line(40, 244, 680, 244, PAPER_LINE, 3)
        rows = int((h - 380) // 46)
        first = max(0, len(game.rounds) - rows)
        for k, scores in enumerate(game.rounds[first:]):
            for i, (_, _, score) in enumerate(scores):
                ui.text(f"{score:+d}", 40 + col * (i + 1) - 12, 276 + 46 * k, "hand", size, RED if score < 0 else INK, "midright")
        if not game.rounds:
            ui.text("No round is finished yet.", W / 2, 300, "hand", 28, FADED, "center")

    def draw_result(self, dt):
        if self.mode == "sudden":
            self.draw_sudden()
            return
        if self.podium:
            self.draw_podium(dt)
            return
        ui, game = self.ui, self.game
        ui.shade(130)
        n, winners = len(game.names), game.winners
        h = 420 + 72 * n
        y = (ui.H - h) / 2
        ui.paper((20, y, 680, h))
        title = (("You win!" if winners[0] == self.ME else f"{game.names[winners[0]]} wins!") if winners
                 else f"Round {len(game.rounds)}")
        size = 62
        while ui.width(title, "display", size) > 620:
            size -= 2
        ui.text(title, W / 2, y + 74, "display", size, INK, "center")
        columns = (("pot", 370), ("hand", 460), ("round", 560), ("total", 672))
        for text, right in columns:
            ui.text(text, right, y + 144, "ui", 25, FADED, "midright")
        for i, k in enumerate(sorted(range(n), key=lambda k: (-game.totals[k], k not in winners))):
            pot, left, score = game.rounds[-1][k]
            cy, font = y + 196 + 72 * i, "handb" if k in winners else "hand"
            if k in winners:
                ui.box((36, cy - 32, 648, 64), GOLD, 12)
            ui.text(ui.fit(self.name(k), font, 30, 238), 48, cy, font, 30, INK)
            if k == game.out:
                ui.text("out", 50, cy + 25, "ui", 19, FADED)
            for (text, color), (_, right) in zip(((f"{pot}", INK), (f"−{left}" if left else "0", RED if left else INK),
                                                  (f"{score:+d}", RED if score < 0 else INK), (f"{game.totals[k]:,}", INK)), columns):
                ui.text(text, right, cy, font, 30, color, "midright")
        note = (f"{self.name(game.champion)} won the tie in sudden death." if game.champion is not None else
                f"A tie for the lead: {'sudden death' if game.sudden else 'another round'} decides." if game.tied else self.praise)
        ui.text(ui.fit(note, "bold", 27, 640), W / 2, y + h - 196, "bold", 27, RED, "center")
        what, act = self.next_step()
        if ui.button((40, y + h - 124, 230, 96), self.leave_label, ink=True, size=29, key=BACK):
            self.leave_result()
        elif not self.decides:
            ui.text(ui.fit(f"Waiting for {self.wire.runner}…", "ui", 28, 390), 480, y + h - 76, "ui", 28, FADED, "center")
        elif ui.button((286, y + h - 124, 394, 96), what, primary=True, size=36):
            act()

    def sudden_layout(self):
        players = sorted(self.duel.players, key=lambda p: p != self.ME)
        pitch = 158
        h = 330 + pitch * len(players)
        y = (self.ui.H - h) / 2
        return (20, y, 680, h), {p: (346, y + 176 + pitch * i) for i, p in enumerate(players)}

    def draw_sudden(self):
        ui, duel = self.ui, self.duel
        ui.shade(130)
        (x, y, w, h), spots = self.sudden_layout()
        ui.paper((x, y, w, h))
        ui.text("Sudden death", W / 2, y + 66, "display", 58, INK, "center")
        over, best = self.turned == 1, duel.best if self.turned == 1 else []
        mine = self.ME in duel.players and self.ME not in duel.picks
        ui.text((f"{self.name(best[0])} {'win' if best[0] == self.ME else 'wins'} the game!" if len(best) == 1 else
                 "A tie again! The highest play on.") if over else
                "Pick one of your three cards. The highest wins." if mine else "The highest card wins, aces high.",
                W / 2, y + 126, "bold", 27, RED if over else INK, "center")
        for p, (cx, cy) in spots.items():
            ui.text(ui.fit(self.name(p), "handb", 32, 280), 50, cy + 56, "handb", 32, INK)
            if over and len(best) < len(duel.players):
                ui.text("highest" if p in best else "out", 50, cy + 94, "ui", 26, RED if p in best else FADED)
            for i, card in enumerate(duel.cards[p]):
                r = (cx + 112 * i, cy, 100, 140)
                picked = duel.picks.get(p) == i
                if picked:
                    ui.box((r[0] - 5, r[1] - 5, 110, 150), BRASS, 12)
                face = max(0, self.turned) if picked else 0
                ui.card(r[0], r[1], 100, card if face > .5 else None, 1.0 if face in (0, 1) else max(.03, abs(2 * face - 1)),
                        p in duel.picks and not picked, self.backs[p])
                if p == self.ME and mine and ui.clicked(r):
                    self.pick(i)
                    mine = False
        if over and self.wire:
            ui.text("The next cards come in a moment." if len(best) > 1 else "", W / 2, y + h - 76, "ui", 27, FADED, "center")
        elif over and ui.button((60, y + h - 124, 600, 96), "Go on" if len(best) == 1 else "Three more cards", primary=True, size=34):
            self.sudden_next(best)

    def draw_help(self):
        draw_help(self.app)


# ---- Hold 'Em ------------------------------------------------------------------------------
class HoldemOptions(holdem_table.HoldemOptions):
    def draw_options(self, top):
        """The options on a tray, from top down; 560 high."""
        ui, cfg = self.ui, self.app.settings.holdem
        ui.tray((20, top, 680, 560))
        for k, (tier, label) in enumerate((("casual", "Casual"), ("pro", "Pro"))):
            if ui.button((44 + 320 * k, top + 20, 312, 64), label, primary=cfg["tier"] == tier, size=30):
                cfg["tier"] = tier
        self.draw_pro(top) if self.pro else self.draw_casual(top)

    def choices(self, y, label, options, key):
        """A row of buttons for one setting. options: [(value, what the button says)]"""
        ui, cfg = self.ui, self.app.settings.holdem
        ui.text(label, 50, y, "display", 34)
        for k, (value, text) in enumerate(options):
            if ui.button((196 + 121 * k, y - 32, 114, 62), text, primary=cfg[key] == value, size=27):
                cfg[key] = value

    def draw_casual(self, top):
        ui, cfg = self.ui, self.app.settings.holdem
        self.choices(top + 128, "Chips", [(n, f"{n:,}") for n in H.CHIPS], "chips")
        small, big = H.blinds_for(cfg["chips"])
        ui.text(f"No limit, blinds of {small} and {big}. The last one with chips wins.", 50, top + 182, "ui", 23, PALE)
        self.choices(top + 236, "Double", [(n, f"every {n}" if n else "never") for n in H.RISES], "rise")
        ui.text(f"The blinds double after every {cfg['rise']} hands." if cfg["rise"] else "The blinds stay the same, so it may take a long time.",
                50, top + 290, "ui", 23, PALE)
        ui.text("Antes", 50, top + 340, "display", 34)
        ui.text("half a small blind from everyone", 196, top + 344, "ui", 23, PALE)
        cfg["ante"] = ui.toggle(568, top + 342, cfg["ante"])
        ui.line(50, top + 384, 670, top + 384, (44, 112, 106), 3)
        for k, (level, words) in enumerate(holdem_table.LEVELS):
            if ui.button((44 + 214 * k, top + 404, 204, 68), holdem_ai.LEVELS[level].name, primary=cfg["level"] == level, size=29):
                cfg["level"] = level
            if cfg["level"] == level:
                prize = self.prize(level)
                ui.text(f"Computers: {words[0].lower()}{words[1:]}", 50, top + 496, "ui", 23, PALE)
                if prize:
                    ui.text(f"Your first win against them today: {prize:,} pro chips.", 50, top + 526, "ui", 23, GOLD)

    def draw_pro(self, top):
        ui, cfg, line = self.ui, self.app.settings.holdem, self.line
        if not line:
            wire = self.app.line
            ui.text("Your pro purse is kept on the server", 50, top + 140, "display", 36)
            words = ("The server has to be updated before there are pro tables." if wire and wire.on else
                     "Sign in under Play online. You get chips every day, buy in at the tables with them, "
                     "and whoever has the most at the end of the month is its champion.")
            for k, text in enumerate(ui.wrap(words, "ui", 27, 620)):
                ui.text(text, 50, top + 196 + 38 * k, "ui", 27, PALE)
            return
        purse, series = line.purse, hasattr(self, "draw_months")
        ui.text("Your purse", 50, top + 120, "display", 34)
        ui.text(f"{purse['chips']:,}", 488 if series else 670, top + 118, "display", 42, BRASS, "midright")
        if series and ui.button((506, top + 92, 170, 56), "Pro series", size=26):
            self.app.overlay = "months"
        left = [f"{level} {self.prize(level):,}" for level in PRIZES if self.prize(level)]
        ui.text(f"{purse['daily']:,} chips every day. Your highest this month: {purse['high']:,}", 50, top + 166, "ui", 23, PALE)
        ui.text(f"First casual win today: {', '.join(left)}" if left else "You have won all the extra chips of today.", 50, top + 196, "ui", 23, PALE)
        for k, (key, label, steps) in enumerate(self.AMOUNTS):
            y = top + 246 + 57 * k
            ui.text(label, 50, y, "display", 32)
            now = cfg[key]
            less, more = self.around(steps, now)
            if ui.button((340, y - 26, 84, 52), "−", less is not None, size=34):
                self.set_amount(key, less)
            ui.text(f"{now:,}" if now else "none", 508, y, "bold", 31, holdem_table.RED_HOT if key == "buy" and now > purse["chips"] else CREAM, "center")
            if ui.button((592, y - 26, 84, 52), "+", more is not None, size=34):
                self.set_amount(key, more)
        holdem_table.fit_stakes(cfg)
        ui.text("Pot limit", 50, top + 474, "display", 32)
        ui.text("no raise above the pot" if cfg["limit"] else "off: bet all you have", 220, top + 478, "ui", 23, PALE)
        cfg["limit"] = ui.toggle(576, top + 474, cfg["limit"])
        ui.text("Each computer has a level that nobody tells you." if self.affordable else
                f"You need {cfg['buy']:,} chips to sit down at this table.", 50, top + 520, "ui", 23, PALE if self.affordable else GOLD)


class HoldemSetup(HoldemOptions, CardSetup, holdem_table.HoldemSetup):
    FIRST, TITLE = "you", "Hold ’Em"

    def table(self, players):
        cfg = self.cfg
        return HoldemTable(self.app, players, cfg["chips"], cfg["rise"], cfg["ante"], level=cfg["level"])

    def draw(self):
        self.GO_ON = (30, self.ui.H - 120, 660, 92), 36
        self.draw_stage() if self.stage else CardSetup.draw(self)

    def draw_months(self):
        ui, purse = self.ui, self.line and self.line.purse
        if not purse:
            self.app.overlay = None
            return
        month_name, h = holdem_table.month_name, ui.H - 60
        ui.paper((20, 30, 680, h))
        ui.text("Pro series", 50, 90, "handb", 44, INK)
        ui.text(month_name(purse["month"], True), 670, 94, "hand", 28, FADED, "midright")
        ui.text("chips now", 520, 142, "ui", 23, FADED, "midright")
        ui.text("highest", 670, 142, "ui", 23, FADED, "midright")
        for i, (name, high, now) in enumerate(purse["ranking"]):
            y = 184 + 52 * i
            ui.text(f"{i + 1}.", 50, y, "hand", 27, FADED)
            ui.text(name, 90, y, "handb", 30, INK)
            ui.text(f"{now:,}", 520, y, "handb", 30, INK, "midright")
            ui.text(f"{high:,}", 670, y, "hand", 27, FADED, "midright")
            ui.line(50, y + 26, 670, y + 26, PAPER_LINE, 2)
        if not purse["ranking"]:
            ui.text("Nobody has played a hand yet.", 50, 190, "hand", 28, FADED)
        top = 196 + 52 * max(1, len(purse["ranking"]))
        ui.text("Champions", 50, top + 30, "handb", 34, INK)
        end = ui.H - 288
        peaks = purse["peaks"] or [None] * len(purse["past"])
        past = list(zip(purse["past"], peaks))[::-1][:max(1, int((end - top - 56) // 74))]
        for i, ((month, name, chips), peak) in enumerate(past):
            y = top + 82 + 74 * i
            ui.text(month_name(month, True), 50, y, "ui", 25, FADED)
            ui.text(name, 300, y, "handb", 28, INK)
            ui.text(f"{chips:,}", 670, y, "handb", 30, INK, "midright")
            if peak:
                ui.text(ui.fit(f"highest at any time: {peak[0]}, {peak[1]:,}", "ui", 22, 620), 50, y + 32, "ui", 22, FADED)
        if not past:
            ui.text("The first one is crowned on the 1st.", 50, top + 82, "hand", 27, FADED)
        ui.line(50, end, 670, end, PAPER_LINE, 3)
        ui.text(ui.fit(f"You: {purse['hands']:,} hands, {purse['won']:,} won, the best {purse['pot']:,} chips", "ui", 25, 620), 50, end + 32, "ui", 25, INK)
        for i, text in enumerate(ui.wrap("Whoever has the most chips when the month ends is its champion, purse and table together.", "ui", 23, 620)):
            ui.text(text, 50, end + 72 + 30 * i, "ui", 23, FADED)
        self.app.close_button("Back")

    def draw_help(self):
        draw_holdem_help(self.app)


def draw_holdem_help(app):
    """Two pages: how it goes, and the hands."""
    ui, hands = app.ui, app.help_hands
    ui.paper((20, 30, 680, ui.H - 60))
    for k, (label, page) in enumerate((("How to play", False), ("The hands", True))):
        if ui.button((44 + 320 * k, 66, 312, 68), label, primary=hands == page, ink=hands != page, size=29):
            app.help_hands = page
    if hands:
        pitch = min(104, (ui.H - 330) / len(holdem_table.HANDS))
        for i, (name, words) in enumerate(holdem_table.HANDS):
            y = 186 + pitch * i
            ui.text(f"{i + 1}.", 50, y, "hand", 26, FADED)
            ui.text(name, 96, y, "bold", 30, INK)
            ui.text(ui.fit(words, "ui", 24, 580), 96, y + 34, "ui", 24, FADED)
    else:
        lines = [(i, line) for i, text in enumerate(holdem_table.HELP_TEXT) for line in ui.wrap(text, "ui", 26, 620)]
        pitch = min(37, (ui.H - 330) / (len(lines) + .4 * lines[-1][0]))
        for k, (i, line) in enumerate(lines):
            ui.text(line, 50, 180 + pitch * (k + .4 * i), "ui", min(26, pitch * .75), INK)
    app.close_button("Back")


class HoldemTable(Cards, holdem_table.HoldemTable):
    """The table on a phone: the others in one row or two, the cards for everyone below them, and mine at the bottom."""
    SMALL, MID, STEP, BIG, BACK, BACK_STEP = 40, 112, 120, 112, 70, 74
    PLATE, CHIP, KNOB = (196, 74), 28, 52
    K, DID, ROOM = 1.32, 20, (186, 188)

    # -- where things are --
    @property
    def felt_end(self):
        return self.ui.H - 330

    @property
    def spare(self):
        """What a longer phone has more than the shortest."""
        return max(0, self.ui.H - MIN_H)

    @property
    def rows(self):
        """Where the plates of the others are, from the top down."""
        first = 232 + self.spare * .1
        return first, first + 190 + self.spare * .12

    @property
    def SEATS(self):
        far, near = self.rows
        left, right = ((126, near), (268, near + 26)), ((594, near), (452, near + 26))
        return {1: [((360, far), (360, far + 116))],
                2: [((210, far), (210, far + 116)), ((510, far), (510, far + 116))],
                3: [((133, far), (133, far + 116)), ((360, far), (360, far + 116)), ((587, far), (587, far + 116))],
                4: [left, ((228, far), (244, far + 116)), ((492, far), (476, far + 116)), right],
                5: [left, ((133, far), (246, far + 116)), ((360, far), (360, far + 116)), ((587, far), (474, far + 116)), right]}

    @property
    def MINE(self):
        return 34, self.felt_end - 26 - self.BIG * rummy_table.TALL

    @property
    def ME_AT(self):
        y = self.felt_end - 26
        return (376, y - 38), (376, y - 108)

    @property
    def BOARD(self):
        far, near = self.rows
        top, bottom = near + 62 if len(self.game.names) > 4 else far + 142, self.MINE[1] - 8
        return 64, top + max(0, bottom - top - 252) / 2

    @property
    def POT(self):
        return 360, self.BOARD[1] + self.MID * rummy_table.TALL + 66

    @property
    def DECK(self):
        return 640, self.MINE[1]

    @property
    def MUCK(self):
        return 560, self.MINE[1]

    def grabbed(self, r):
        """A finger may slide from here on, or just tap."""
        ui = self.ui
        return ui.down and ui.over(r) or ui.clicked(r)

    # -- drawing --
    def draw(self):
        ui, game = self.ui, self.game
        ui.wood()
        ui.text(f"Hand {game.hand_no}", 24, 36, "display", 40)
        ante = f" + {game.ante_now:,}" if game.ante_now else ""
        ui.text(ui.fit(f"blinds {game.small:,}/{game.big:,}{ante}", "ui", 23, (self.EMOJI[0] if ui.emotes else 604 - 124 * len(self.keys)) - 34), 24, 74, "ui", 23, SOFT)
        ui.tray((14, 96, 692, self.felt_end - 96))
        self.draw_table()
        if self.mode == "play":
            self.draw_controls()

    def pill(self, text, x, y, size, room):
        """Returns how high it is."""
        ui, size = self.ui, 27
        while size > 22 and ui.width(text, "bold", size) > room:
            size -= 1
        lines = ui.wrap(text, "bold", size, room)[:3]
        w, h = max(ui.width(line, "bold", size) for line in lines) + 46, 20 + size * 1.25 * len(lines)
        ui.box((x - w / 2, y, w, h), BRASS, 26, (122, 84, 34), 3)
        for i, line in enumerate(lines):
            ui.text(line, x, y + 10 + size * 1.25 * (i + .47), "bold", size, DARK, "center")
        return h

    def draw_banner(self, over):
        if over:
            y = self.BOARD[1] + self.MID * rummy_table.TALL + 12
            for line in self.banner[:3]:
                y += self.pill(line, W / 2, y, 27, 610) + 6
        elif self.toast:
            self.pill(self.toast[0], W / 2, self.BOARD[1] - 26, 27, 610)

    @property
    def shown_keys(self):
        return len(self.keys)

    @property
    def keys(self):
        """[(label, what it opens, whether it stands out)]"""
        keys = [("Log", "pad", False)]
        if self.app.talks:
            new = self.app.line.news
            keys.append((f"Chat {new}" if new else "Chat", "chat", bool(new)))
        if self.pro and self.ME >= 0:
            keys.append(("Sure?" if self.leaving else "Leave", "leave", bool(self.leaving)))
        return keys

    def draw_top(self):
        ui, keys = self.ui, self.keys
        for k, (label, what, hot) in enumerate(keys):
            if ui.button((604 - self.pitch * (len(keys) - k), 14, self.pitch - 6, 72), label, primary=hot, size=26):
                self.kick = None
                if what == "leave":
                    self.get_up()
                else:
                    self.app.overlay = what
                return True
        pressed = ui.button((606, 14, 98, 72), "")
        for k in (-1, 0, 1):
            ui.line(634, 50 + 14 * k, 676, 50 + 14 * k, CREAM, 5)
        if pressed:
            self.app.overlay = "menu"
        return pressed

    def draw_controls(self):
        ui, hint, steps = self.ui, self.hint(), self.steps
        size = 27
        while size > 20 and ui.width(hint, "bold", size) > 676:
            size -= 1
        ui.text(ui.fit(hint, "bold", size, 676), 24, ui.H - 300, "bold", size, BRASS if self.mine else SOFT)
        if self.holding and self.game.phase != H.OVER:
            ui.text(f"You have: {self.lower(self.holding)}", 24, ui.H - 264, "ui", 25, GOLD)
        if self.draw_top():
            return
        if steps is None and self.mine and self.game.can_raise:
            self.draw_raise()
        else:
            self.sliding = False
            rows = [row for line in self.news[-3:] for row in ui.wrap(line, "ui", 24, 670)][-3:]
            for i, row in enumerate(rows):
                ui.text(row, 24, ui.H - 218 + 33 * i, "ui", 24, SOFT if i < len(rows) - 1 else CREAM)
        if steps is None:
            self.draw_betting()
            return
        wide = (688 - 12 * (len(steps) - 1)) / max(1, len(steps))
        for k, (label, do, can, first) in enumerate(steps):
            if ui.button((16 + (wide + 12) * k, ui.H - 108, wide, 92), label, can, first, 32):
                do()
                return

    def draw_raise(self):
        """How much it is to be."""
        ui, y = self.ui, self.ui.H - 240
        least, most = self.limits()
        for k, (label, to) in enumerate(self.bets()):
            if ui.button((16 + 174 * k, y, 166, 58), label, size=26):
                self.bet = to
        step = max(1, self.game.small)
        if ui.button((16, y + 66, 76, 58), "−", self.bet > least, size=34):
            self.bet = max(least, self.bet - step)
        if ui.button((628, y + 66, 76, 58), "+", self.bet < most, size=34):
            self.bet = min(most, self.bet + step)
        self.slide((104, y + 64, 512, 62), least, most, step)

    def draw_betting(self):
        ui, game, mine, y = self.ui, self.game, self.mine, self.ui.H - 108
        call = game.to_call if mine else 0
        may = mine and game.can_raise
        if ui.button((16, y, 188, 92), "Fold", mine and bool(call), size=32):
            self.act(H.FOLD)
        elif ui.button((212, y, 232, 92), f"All in {call:,}" if call and call == game.stacks[self.ME] else f"Call {call:,}" if call else "Check",
                       mine, bool(call) or not mine, 32):
            self.act(H.CALL if call else H.CHECK)
        elif ui.button((452, y, 252, 92), self.raise_label(self.bet, 0) if may else "Raise", may, size=32):
            self.act(H.RAISE, self.bet)

    def draw_pad(self):
        """How things stand, and what happened."""
        ui, facts = self.ui, self.facts
        ui.paper((20, 30, 680, ui.H - 60))
        ui.text("Hold ’Em", 50, 90, "handb", 44, INK)
        ui.text(f"hand {self.game.hand_no}", 670, 94, "hand", 28, FADED, "midright")
        for i, (what, value) in enumerate(facts):
            y = 156 + 50 * i
            ui.text(what, 50, y, "ui", 27, FADED)
            ui.text(value, 670, y, "handb", 29, INK, "midright")
            ui.line(50, y + 25, 670, y + 25, PAPER_LINE, 2)
        top = 156 + 50 * len(facts) + 20
        rows = [(i, row) for i, line in enumerate(self.news) for row in ui.wrap(line, "ui", 26, 620)]
        for k, (i, row) in enumerate(rows[-int((ui.H - 160 - top) // 36):]):
            ui.text(row, 50, top + 36 * k, "ui", 26, INK if i == len(self.news) - 1 else FADED)

    def draw_result(self, dt):
        if self.podium:
            self.draw_podium(dt)
        elif self.ui.button((16, self.ui.H - 108, 688, 92), "Back", primary=True, size=34, key=BACK):
            self.details = False

    def draw_help(self):
        draw_holdem_help(self.app)


# ---- playing online ---------------------------------------------------------------------
# ---- Dominoes ------------------------------------------------------------------------------
class DominoOptions(domino_table.DominoOptions):
    def draw_options(self, top):
        """The options on a tray, from top down; 560 high."""
        ui, cfg = self.ui, self.cfg
        ui.tray((20, top, 680, 560))
        for k, (key, kind) in enumerate(D.KINDS.items()):
            r = (44 + 214 * k, top + 18, 204, 58) if k < 3 else (44 + 320 * (k - 3), top + 84, 312, 58)
            if ui.button(r, kind.name, primary=cfg["kind"] == key, size=27):
                cfg["kind"] = key
        kind = D.KINDS[cfg["kind"]]
        ui.text(ui.fit(kind.line, "ui", 23, 630), 50, top + 166, "ui", 23, PALE)
        ui.text("Play to", 50, top + 222, "display", 34)
        if ui.field((170, top + 190, 110, 62), f"{cfg['target']}"):
            def then(typed):
                digits = "".join(ch for ch in typed if ch.isdecimal() and ch.isascii())[:6]
                if digits:
                    self.set_target(int(digits))
            ui.ask("Play to how many points?", "", 6, then)
        for k, points in enumerate((50, 100, 150, 250)):
            if ui.button((292 + 97 * k, top + 190, 90, 62), f"{points:,}", primary=cfg["target"] == points, size=27):
                self.set_target(points)
        for k, (level, words) in enumerate(domino_table.LEVELS):
            if ui.button((44 + 214 * k, top + 274, 204, 64), domino_ai.LEVELS[level].name, primary=cfg["level"] == level, size=28):
                cfg["level"] = level
            if cfg["level"] == level:
                ui.text(ui.fit(words, "ui", 23, 630), 50, top + 362, "ui", 23, PALE)
        ui.line(50, top + 388, 670, top + 388, (44, 112, 106), 3)
        four = self.four
        for key, label, words, y, able in (
                ("partners", "Partners", "Two against two." if four else "For four players.", top + 428, four),
                ("muggins", "Muggins", "Forget to count your points, and others may." if kind.fives else "For All Fives, and Fives and Threes.", top + 502, kind.fives)):
            ui.text(label, 50, y - 8, "display", 34, alpha=255 if able else 120)
            ui.text(words, 50, y + 24, "ui", 23, PALE)
            cfg[key] = ui.toggle(568, y, cfg[key], able)


class DominoSetup(DominoOptions, PhonePicker, CardSetup, domino_table.DominoSetup):
    FIRST = "you"

    def show_painted(self, player, y):
        sway = 5 * math.sin(self.turn * 1.4)
        self.show_bones((None, 262, y + 258, 82, -14 - sway), (D.TILES.index((5, 6)), 150, y + 276, 94, 8 + sway))

    def more_paint(self, player, y):
        self.choose_top((60, y + 978, 292, 84), 28)

    def draw_mine(self, y):
        self.show_bones((27, 618, y, 25, 0), (None, 652, y, 25, 0))
        if self.ui.button((400, y - 28, 190, 56), "Colors", size=25, ink=True):
            self.show_part(2)
            self.app.overlay = "dice"
        return True

    def table(self, players):
        cfg = self.cfg
        return DominoTable(self.app, players, cfg["target"], cfg["kind"], cfg["level"], cfg["partners"], cfg["muggins"])

    def draw_help(self):
        draw_domino_help(self.app)


def draw_domino_help(app):
    draw_help(app, "Dominoes", domino_table.HELP_TEXT)


class Tiles:
    """Draws the tiles of one set."""
    def __init__(self, ui, paint=domino_table.CLASSIC, back=""):
        self.ui, self.paint, self.back = ui, paint, back

    def draw(self, tile, x, y, width, turn=0, face=1.0, alpha=255, shadow=True):
        self.ui.tile(tile if face > .5 else None, self.paint, x, y, width, turn, alpha, shadow, 1 if face in (0, 1) else max(.03, abs(2 * face - 1)), self.back)


class DominoTable(Cards, domino_table.DominoTable):
    """The table on a phone. The line runs down the long side; a tile is picked with a tap and put down with another,
    or pulled to its place with a finger."""
    BONES = Tiles
    SIZES = (62, 54, 47, 41, 36, 31, 26, 22, 19, 16)
    HELD, SMALL, BIG, SHUFFLED, DOWN, NEAR = 17, 20, 84, 46, 62, 80
    LAST = "Last hand"

    # -- where things are --
    @property
    def felt_end(self):
        return self.ui.H - 396

    @property
    def rows(self):
        """How many of the others stand in each row at the top."""
        others = len(self.game.names) - (self.ME >= 0)
        return [others] if others <= 3 else [others - others // 2, others // 2]

    def plates(self):
        n, found, k = len(self.game.names), {}, 0
        for row, count in enumerate(self.rows):
            w = 672 / count
            for i in range(count):
                found[(self.ME + 1 + k) % n] = 24 + w * i + 3, 106 + 94 * row, w - 6, 88
                k += 1
        return found

    @property
    def BOARD(self):
        top = 106 + 94 * len(self.rows) + 2
        return 26, top, 668, self.felt_end - 66 - top

    @property
    def YARD(self):
        return 32, self.felt_end - 56

    def yard_spots(self):
        yard = self.game.yard
        step = min(28, 470 / max(1, len(yard)))
        return [(t, 42 + step * i, self.felt_end - 36, self.SMALL) for i, t in enumerate(yard)]

    def hand_spots(self):
        """In two rows once there are too many to hit with a finger."""
        if self.ME < 0:
            return []
        hand = sorted(self.game.hands[self.ME], key=lambda t: D.TILES[t])
        rows = [hand] if len(hand) <= 11 else [hand[:-(-len(hand) // 2)], hand[-(-len(hand) // 2):]]
        most = self.BIG if len(rows) == 1 else 44
        step = min(most + 8, 692 / max(1, len(rows[0])))
        w, spots = min(most, step - 5), []
        for k, row in enumerate(rows):
            y = self.ui.H - 218 + (0 if len(rows) == 1 else 48 * (2 * k - 1))
            x = W / 2 - step * (len(row) - 1) / 2
            spots += [(t, x + step * i, y - (10 if t == self.picked else 0), w) for i, t in enumerate(row)]
        return spots

    def seat(self, p):
        if p == self.ME:
            return W / 2, self.felt_end - 100
        x, y, w, h = self.plates()[p]
        return x + w / 2, y + h + 50

    def hint(self):
        return super().hint().replace("Click", "Tap")

    # -- drawing --
    def draw(self):
        ui, game = self.ui, self.game
        ui.wood()
        ui.text("Dominoes", 24, 52, "display", 50)
        ui.tray((14, 96, 692, self.felt_end - 96))
        self.place()
        for p, (x, y, w, h) in self.plates().items():
            now = p == game.current and game.phase == D.PLAY and self.mode == "play"
            ui.box((x, y, w, h), FELT_DARK, 14, BRASS if now else (12, 46, 45), 3)
            total = f"{game.totals[p]:,}"
            ui.text(ui.fit(game.names[p], "bold", 25, w - 40 - ui.width(total, "bold", 25)), x + 12, y + 21, "bold", 25, BRASS if now else CREAM)
            ui.text(total, x + w - 12, y + 21, "bold", 25, PALE, "midright")
            held = 24 + min(self.HELD + 4, (w - 24) / max(1, len(game.hands[p]))) * len(game.hands[p])
            note = self.did.get(p) or ("partner" if p in self.mates else "")
            if note and ui.width(note, "ui", 21) < w - held - 12:
                ui.text(note, x + w - 12, y + 62, "ui", 21, PALE, "midright")
        y = self.felt_end - 36
        if game.rules.fives and not game.muggins and game.line:
            ui.text(f"Ends: {game.count}", 688, y, "bold", 27, BRASS if game.points_for(game.count) else PALE, "midright")
        elif game.yard and self.age > self.MIX:
            ui.text("boneyard" if game.rules.draws else "sleeping", 688, y, "ui", 24, PALE, "midright")
        self.draw_tiles()
        for text, x, y, age, color in self.floats:
            room = ui.width(text, "display", 58) / 2 + 20
            x = max(room, min(W - room, x))
            for off, ink in ((3, DARK), (0, color)):
                ui.text(text, x + off, y - 40 - 50 * age + off, "display", 58, ink, "center", int(255 * min(1, (1.7 - age) * 2)))
        self.draw_controls()

    def draw_controls(self):
        ui, game = self.ui, self.game
        if self.toast:
            lines = ui.wrap(self.toast[0], "bold", 27, 600)[:2]
            w = max(ui.width(line, "bold", 27) for line in lines) + 56
            y = self.BOARD[1] + 10
            ui.box(((W - w) / 2, y, w, 24 + 36 * len(lines)), BRASS, 30, (122, 84, 34), 3)
            for i, line in enumerate(lines):
                ui.text(line, W / 2, y + 30 + 36 * i, "bold", 27, DARK, "center")
        size, hint = 27, self.hint()
        while size > 20 and ui.width(hint, "bold", size) > 676:
            size -= 1
        ui.text(ui.fit(hint, "bold", size, 676), 24, ui.H - 370, "bold", size, BRASS if self.mine else SOFT)
        mine = f"You: {game.totals[self.ME]:,}" if self.ME >= 0 else ""
        ui.text(mine, 696, ui.H - 334, "bold", 27, CREAM, "midright")
        if self.news:
            ui.text(ui.fit(self.news[-1], "ui", 24, 650 - ui.width(mine, "bold", 27)), 24, ui.H - 334, "ui", 24, SOFT)
        if self.mode != "play" or self.draw_top():
            return
        y, counts = ui.H - 108, game.muggins and self.ME >= 0
        text, usable, act = self.main_button()
        if ui.button((16, y, 400 if counts else 688, 92), text, usable, self.ME >= 0, 34):
            act()
        elif counts and ui.button((424, y, 280, 92), "Count my points!", game.phase == D.PLAY, size=29):
            self.act_call(self.ME)
        else:
            self.touch()

    def draw_top(self):
        ui, keys, new = self.ui, [("Scores", "pad")], 0
        if self.app.talks:
            new = self.app.line.news
            keys.append((f"Chat {new}" if new else "Chat", "chat"))
        x = 604 - self.pitch * len(keys)
        for k, (label, what) in enumerate(keys):
            if ui.button((x + self.pitch * k, 14, self.pitch - 6, 72), label, primary=what == "chat" and bool(new), size=26):
                self.kick, self.app.overlay = None, what
                return True
        pressed = ui.button((606, 14, 98, 72), "")
        for k in (-1, 0, 1):
            ui.line(634, 50 + 14 * k, 676, 50 + 14 * k, CREAM, 5)
        if pressed:
            self.app.overlay = "menu"
        return pressed

    def under(self, spots):
        """The tile of mine under the finger."""
        x, y = self.ui.mouse
        return next((t for t, tx, ty, w in spots if abs(x - tx) < w / 2 + 4 and abs(y - ty) < w + 12), None)

    def touch(self):
        ui, game = self.ui, self.game
        if not self.mine:
            self.drag = None
            if game.current != self.ME:
                self.picked = None
            return
        if ui.down:                                 # a finger on one of my tiles: a tap picks it, pulling moves it
            self.drag, self.grip, self.pulled = self.under(self.hand_spots()), ui.mouse, False
        if self.drag is not None:
            tile = self.drag
            if not self.pulled and math.hypot(ui.mouse[0] - self.grip[0], ui.mouse[1] - self.grip[1]) > 24 and game.places(tile):
                self.pulled, self.picked = True, tile
            if self.pulled:
                bone = self.sprites[tile]
                size = self.targets()[0][4] if self.targets() else bone.w
                bone.x, bone.y, bone.w = ui.mouse[0], ui.mouse[1] - 70, max(size, 40)      # above the finger, so that it can be seen
            if ui.held:
                return
            self.drag = None
            if self.pulled:
                ui.click, ui.mouse = None, (ui.mouse[0], ui.mouse[1] - 70)
                spot = self.nearest_for(tile)
                if spot:
                    self.act_play(tile, spot)
                return
        if not ui.click:
            return
        spot, tile = self.nearest(self.targets()), self.under(self.hand_spots())
        if spot:
            ui.click = None
            self.act_play(self.picked, spot[0])
        elif tile is not None:
            ui.click, places = None, game.places(tile)
            if not places:
                self.say(f"The {domino_table.label(tile)} does not fit anywhere." if game.line else f"The {domino_table.label(game.opener)} has to start.", 1.6)
            elif tile == self.picked and len(places) == 1:
                self.act_play(tile, places[0])
            else:
                self.picked = None if tile == self.picked else tile
                self.sounds.play("tap")
        elif game.can_draw:
            at = next((i for i, (_, x, y, w) in enumerate(self.yard_spots()) if abs(ui.mouse[0] - x) <= 14 and abs(ui.mouse[1] - y) < 34), None)
            if at is not None:
                ui.click = None
                self.act_draw(at)

    # -- overlays --
    def draw_pad(self):
        """The hands so far."""
        ui, game = self.ui, self.game
        sides, h = game.sides, ui.H - 60
        ui.paper((20, 30, 680, h))
        ui.text("Dominoes", 50, 90, "handb", 46, INK)
        about = f"{game.rules.name} to {game.target:,}" + (", muggins" if game.muggins else "")
        ui.text(about, 670, 94, "hand", 25, FADED, "midright")
        col, size = 640 / len(sides), 34 if len(sides) < 5 else 31
        two = 34 * game.partners
        for i, side in enumerate(sides):
            cx = 40 + col * (i + 1) - 12
            for k, p in enumerate(sorted(side, key=lambda p: p != self.ME)):
                ui.text(ui.fit(self.name(p), "handb", 27, col - 16), cx, 156 + 34 * k, "handb", 27, INK, "midright")
            ui.text(f"{game.totals[side[0]]:,}", cx, 212 + two, "handb", size + 4, INK, "midright")
        for y in (184, 244):
            ui.line(40, y + two, 680, y + two, PAPER_LINE, 3)
        rows = int((h - 380 - two) // 46)
        for k, scores in enumerate(game.rounds[-rows:]):
            for i, side in enumerate(sides):
                got = sum(scores[side[0]])
                ui.text(f"+{got}" if got else "–", 40 + col * (i + 1) - 12, 276 + two + 46 * k, "hand", size, INK if got else FADED, "midright")
        if not game.rounds:
            ui.text("No hand is finished yet.", W / 2, 300 + two, "hand", 28, FADED, "center")

    def draw_result(self, dt):
        if self.podium:
            self.draw_podium(dt)
            return
        ui, game = self.ui, self.game
        sides = sorted(game.sides, key=lambda s: (-game.totals[s[0]], game.best not in s))
        tall = 136 if game.partners else 100
        h = 350 + tall * len(sides)
        y = (ui.H - h) / 2
        ui.shade(130)
        ui.paper((20, y, 680, h))
        size = 62
        while ui.width(self.title, "display", size) > 620:
            size -= 2
        ui.text(self.title, W / 2, y + 74, "display", size, INK, "center")
        columns = ((("in play", 460),) if game.rules.fives else ()) + (("hand", 560), ("total", 672))
        for text, right in columns:
            ui.text(text, right, y + 136, "ui", 24, FADED, "midright")
        for i, side in enumerate(sides):
            top, won = y + 156 + tall * i, game.best in side
            if won:
                ui.box((36, top + 2, 648, tall - 6), GOLD, 12)
            font, pair = "handb" if won else "hand", sorted(side, key=lambda p: p != self.ME)
            for k, p in enumerate(pair):
                line = top + tall / len(pair) * k
                wide = len(pair) > 1
                hand, step = sorted(game.hands[p]), min(29, 250 / max(1, len(game.hands[p])))
                ui.text(ui.fit(self.name(p), font, 28, 150 if wide else 290), 48, line + (34 if wide else 26), font, 28, INK)
                for j, t in enumerate(hand):
                    self.bones.draw(t, (216 if wide else 62) + step * j, line + (34 if wide else 69), 24)
                if not hand:
                    ui.text("out", 200 if wide else 50, line + (34 if wide else 68), "hand", 24, RED)
            played, end = game.rounds[-1][side[0]]
            values = ((f"+{played}" if played else "–",) if game.rules.fives else ()) + (f"+{end}" if end else "–", f"{game.totals[side[0]]:,}")
            for text, (_, right) in zip(values, columns):
                ui.text(text, right, top + tall / 2 - (22 if not game.partners else 0), font, 30, INK, "midright")
        note = ("Nobody could play: the fewest pips win." if game.blocked else
                f"{self.side_name(game.best)} got to {game.target:,} in the middle of the hand." if game.out is None else self.praise)
        ui.text(ui.fit(note, "bold", 26, 640), W / 2, y + h - 158, "bold", 26, RED, "center")
        if ui.button((40, y + h - 124, 230, 96), self.leave_label, ink=True, size=29, key=BACK):
            self.leave_result()
        elif not self.decides:
            ui.text(ui.fit(f"Waiting for {self.wire.runner}…", "ui", 28, 390), 480, y + h - 76, "ui", 28, FADED, "center")
        elif ui.button((286, y + h - 124, 394, 96), "Play again" if game.winners else "Next hand", primary=True, size=36):
            self.play_again() if game.winners else self.next_hand()

    def draw_help(self):
        draw_domino_help(self.app)


# ---- Spades ----------------------------------------------------------------------------------
class SpadesOptions(CardOptions, spades_table.SpadesOptions):
    POINTS, RULE = (200, 300, 500, 1000), ("jokers", "Jokers", "House rule: two jokers are the highest spades.")
    WORDS, LEVELS = spades_table.LEVELS, spades_ai.LEVELS

    def draw_options(self, top):
        self.draw_choices(top, self.cfg)


class SpadesSetup(SpadesOptions, CardSetup, spades_table.SpadesSetup):
    FIRST = "you, and you deal first"

    def draw_options(self, top):
        me, left, mate, right = self.players
        self.ui.text(self.ui.fit(f"You and {mate} play against {left} and {right}.", "hand", 28, 620), 50, top - 76, "hand", 28, INK)
        super().draw_options(top)

    def table(self, players):
        cfg = self.cfg
        return SpadesTable(self.app, players, cfg["target"], cfg["level"], cfg["jokers"])

    def draw_help(self):
        draw_spades_help(self.app)


def draw_spades_help(app):
    draw_help(app, "Spades", spades_table.HELP_TEXT)


class SpadesTable(Cards, spades_table.SpadesTable):
    """The table on a phone: the score in the corners, a partner across, and my hand in two rows. A card is picked with a tap
    and played with another, or with the button."""
    BIG, MID, HELD = 110, 100, 34
    OFFSET = (0, 78), (-102, 0), (0, -78), (102, 0)
    TOP = 110                                       # of the felt

    # -- where things are --
    @property
    def felt_end(self):
        return self.ui.H - 430

    @property
    def MIDDLE(self):
        return W / 2, (self.TOP + 128 + self.felt_end - 96) / 2

    def plates(self):
        y = self.MIDDLE[1] - 64
        spots = (170, self.felt_end - 96, 380, 78), (24, y, 168, 128), (250, self.TOP, 220, 128), (528, y, 168, 128)
        return {p: (*spots[0][:3], 128) if self.ME < 0 and not self.place_of(p) else spots[self.place_of(p)] for p in range(4)}

    def held_spots(self, p, n, r):
        step = min(15, (r[2] - 24 - self.HELD) / max(1, n - 1))
        x0 = r[0] + (r[2] - self.HELD - step * (n - 1)) / 2
        return [(x0 + step * i, r[1] + 73) for i in range(n)]

    def emote_at(self, p):
        x, y = super().emote_at(p)
        return x, y - 170 * (p == self.ME)          # not over my cards

    def hand_spots(self):
        """In two rows once there are too many to hit with a finger."""
        cards, spots = self.sorted_hand(), []
        rows = [cards] if len(cards) <= 7 else [cards[:-(-len(cards) // 2)], cards[-(-len(cards) // 2):]]
        for k, row in enumerate(rows):
            step = min(self.BIG + 4, (680 - self.BIG) / max(1, len(row) - 1))
            x0 = 360 - (self.BIG + step * (len(row) - 1)) / 2
            y = self.ui.H - 334 + (40 if len(rows) == 1 else 74 * k)
            spots += [(c, x0 + step * i, y - (18 if c == self.picked else 0)) for i, c in enumerate(row)]
        return spots

    # -- drawing --
    def draw(self):
        ui, game = self.ui, self.game
        ui.wood()
        ui.text("Spades", 24, 52, "display", 54)
        ui.tray((14, 96, 692, self.felt_end - 96))
        for i, side in enumerate(self.sides):
            self.draw_side(side, (24 + 454 * i, self.TOP, 218, 128))
        for p, r in self.plates().items():
            now = p == game.current and game.phase != S.OVER and not self.shown
            note, line = self.note(p), self.bid_line(p)
            ui.box(r, FELT_DARK, 14, BRASS if now else (12, 46, 45), 3)
            room = 40 * (p == game.dealer)
            ui.text(ui.fit(self.name(p), "bold", 25, r[2] - 24 - room), r[0] + 12, r[1] + 23, "bold", 25, BRASS if now else CREAM)
            if room:                                # whoever dealt
                ui.box((r[0] + r[2] - 42, r[1] + 7, 32, 32), BRASS, 16)
                ui.text("D", r[0] + r[2] - 26, r[1] + 23, "bold", 22, DARK, "center")
            color = (240, 140, 120) if game.bids[p] == 0 and game.won[p] else PALE
            ui.text(ui.fit("away" if note == "away" else line, "ui", 22, r[2] - 24), r[0] + 12, r[1] + 54, "ui", 22, color)
            if p == self.ME:
                self.draw_tricks(p, r[0] + r[2] - 14, r[1] + 55)
        self.draw_cards()
        self.draw_controls()

    def draw_tricks(self, p, right, y):
        """A dot for every trick that was bid, filled once it is won; bags are red. They end at right."""
        game, bid = self.game, self.game.bids[p] or 0
        n = max(bid, game.won[p])
        for k in range(n):
            color = BRASS if k < bid else (206, 78, 62)
            self.ui.box((right - 17 * (n - k), y - 7, 14, 14), color if k < game.won[p] else FELT_DARK, 7, color, 2)

    def draw_side(self, side, r):
        """The score of two partners, and how this hand goes for them."""
        ui, game, (x, y, w, h) = self.ui, self.game, r
        ui.box(r, PAPER, 12)
        ours = self.ME >= 0 and side == self.sides[0]
        ui.text("You two" if ours else ui.fit(self.side_name(side), "hand", 24, w - 24), x + 12, y + 22, "handb" if ours else "hand", 24, INK)
        total = game.totals[side]
        ui.text(f"{total:,}", x + w - 14, y + 61, "handb", 40, RED if total < 0 else INK, "midright")
        bags = game.bags[side]
        ui.text(f"{bags} bag{'' if bags == 1 else 's'}", x + 12, y + 64, "ui", 21, RED if bags > 7 else FADED)
        said = [game.bids[p] for p in (side, side + 2) if game.bids[p] is not None]
        text = f"bid {game.contract(side)}" + ("" if len(said) == 2 else " so far") + (f", won {game.taken(side)}" if game.phase != S.BID else "") if said else "no bid yet"
        ui.text(text, x + 12, y + 102, "ui", 23, INK if said else FADED)

    draw_top = DominoTable.draw_top

    def draw_controls(self):
        ui, game = self.ui, self.game
        size, hint = 27, self.hint()
        while size > 21 and ui.width(hint, "bold", size) > 676:
            size -= 1
        ui.text(ui.fit(hint, "bold", size, 676), 24, ui.H - 404, "bold", size, BRASS if self.mine else SOFT)
        if self.news:
            ui.text(ui.fit(self.news[-1], "ui", 24, 676), 24, ui.H - 370, "ui", 24, SOFT)
        done = self.mode == "play" and (self.bidding and self.draw_bids() or self.draw_top())
        if self.toast:
            lines = ui.wrap(self.toast[0], "bold", 27, 600)[:2]
            w = max(ui.width(line, "bold", 27) for line in lines) + 56
            ui.box(((W - w) / 2, self.TOP + 136, w, 24 + 36 * len(lines)), BRASS, 30, (122, 84, 34), 3)
            for i, line in enumerate(lines):
                ui.text(line, W / 2, self.TOP + 166 + 36 * i, "bold", 27, DARK, "center")
        if done or self.mode != "play":
            return
        r = (16, ui.H - 100, 688, 84)
        if self.ME < 0:
            if ui.button(r, "Stop watching", primary=True, size=34):
                self.quit_game()
        elif game.phase == S.PLAY and ui.button(r, "Play it", self.mine and self.picked is not None, True, 34):
            self.act_play(self.picked)
        else:
            self.touch()

    def draw_bids(self):
        """Choosing my bid, in the middle of the table. True if something was done."""
        ui, game, me = self.ui, self.game, self.ME
        mate, x = game.partner(me), 200
        said = game.bids[mate]
        about = f"{game.names[mate]} bid {bid_name(said, game.blind[mate])}" if said is not None else ""
        if game.may_blind(me):
            y = self.MIDDLE[1] - 190
            ui.paper((x, y, 320, 380))
            ui.text(ui.fit(f"You are {game.totals[1 - me % 2] - game.totals[me % 2]} behind", "handb", 32, 290), W / 2, y + 50, "handb", 32, INK, "center")
            for i, line in enumerate((*ui.wrap("Blind nil: 200 for taking no trick, or 200 off.", "ui", 23, 280), about)[:4]):
                ui.text(ui.fit(line, "ui", 23, 290), W / 2, y + 96 + 31 * i, "ui", 23, INK, "center")
            if ui.button((x + 16, y + 196, 288, 78), "Bid blind nil", ink=True, size=28):
                self.act_bid(0, True)
                return True
            if ui.button((x + 16, y + 286, 288, 78), "Look at my cards", primary=True, size=28):
                self.act_look()
                return True
            return False
        y = self.MIDDLE[1] - 205
        ui.paper((x, y, 320, 410))
        ui.text("Your bid", x + 18, y + 42, "handb", 31, INK)
        ui.text(ui.fit(about, "ui", 21, 165), x + 304, y + 43, "ui", 21, FADED, "midright")
        for n in range(S.TRICKS + 1):
            r = (x + 14 + 74 * (n % 4), y + 68 + 63 * (n // 4), 68, 58)
            if ui.button(r, "Nil" if n == 0 else f"{n}", primary=self.number == n, ink=self.number != n, size=28):
                self.number = n
        text = "How many?" if self.number is None else "Bid nil: no trick" if self.number == 0 else f"Bid {self.number}"
        if ui.button((x + 14, y + 326, 292, 72), text, self.number is not None, True, 29):
            self.act_bid(self.number)
            return True
        return False

    def touch(self):
        ui, game = self.ui, self.game
        if not self.mine or game.phase != S.PLAY:
            self.picked = None
            return
        card = self.under_mouse() if ui.click else None
        if card is None:
            return
        ui.click = None
        if card not in game.legal():
            self.say(self.why_not(), 1.8)
        elif card == self.picked:
            self.act_play(card)
        else:
            self.picked = card
            self.sounds.play("tap")

    # -- overlays --
    def draw_pad(self):
        """The hands so far."""
        ui, game = self.ui, self.game
        ui.paper((20, 30, 680, ui.H - 60))
        ui.text("Spades", 50, 90, "handb", 46, INK)
        ui.text(f"to {game.target:,}" + (", jokers" if game.jokers else ""), 670, 94, "hand", 26, FADED, "midright")
        for i, side in enumerate(self.sides):
            right = 352 + 322 * i
            ui.text(ui.fit(self.side_name(side), "handb", 27, 296), right, 156, "handb", 27, INK, "midright")
            ui.text(f"{game.totals[side]:,}", right, 212, "handb", 42, RED if game.totals[side] < 0 else INK, "midright")
            ui.text(f"{game.bags[side]} of 10 bags", right - 296, 216, "ui", 22, FADED)
        for y in (184, 246):
            ui.line(40, y, 680, y, PAPER_LINE, 3)
        rows = int((ui.H - 440) // 50)
        for k, hand in enumerate(game.rounds[-rows:]):
            for i, side in enumerate(self.sides):
                r, right = hand[side], 352 + 322 * i
                nils = "".join(", nil" if n > 0 else ", no nil" for _, n in r["nils"])
                ui.text(ui.fit(f"{r['won']} of {r['bid']}{nils}", "ui", 23, 200), right - 296, 280 + 50 * k, "ui", 23, FADED)
                ui.text(f"{r['score']:+d}", right, 280 + 50 * k, "hand", 32, RED if r["score"] < 0 else INK, "midright")
        if not game.rounds:
            ui.text("No hand is finished yet.", W / 2, 300, "hand", 28, FADED, "center")

    def draw_result(self, dt):
        if self.podium:
            self.draw_podium(dt)
            return
        ui, game = self.ui, self.game
        rows = [self.result_rows(side) for side in self.sides]
        tall = 164 + 38 * max(map(len, rows))
        h = 320 + 2 * tall
        y = (ui.H - h) / 2
        ui.shade(130)
        ui.paper((20, y, 680, h))
        size = 62
        while ui.width(self.title, "display", size) > 620:
            size -= 2
        ui.text(self.title, W / 2, y + 74, "display", size, INK, "center")
        for i, side in enumerate(self.sides):
            top, r = y + 126 + (tall + 8) * i, game.rounds[-1][side]
            if game.winner == side:
                ui.box((36, top, 648, tall), GOLD, 12)
            ui.text(ui.fit(self.side_name(side), "handb", 31, 400), 54, top + 32, "handb", 31, INK)
            ui.text(f"{game.bags[side]} of 10 bags", 668, top + 32, "ui", 24, FADED, "midright")
            for k, (what, n) in enumerate(rows[i]):
                ui.text(ui.fit(what, "hand", 27, 480), 54, top + 76 + 38 * k, "hand", 27, INK)
                ui.text(f"{n:+d}" if n else "0", 668, top + 76 + 38 * k, "hand", 29, RED if n < 0 else INK, "midright")
            end = top + tall - 84
            ui.line(54, end - 4, 668, end - 4, INK, 2)
            total = game.totals[side]
            for k, (what, n, font, wide) in enumerate((("This hand", f"{r['score']:+d}", "hand", 29), ("Total", f"{total:,}", "handb", 35))):
                ui.text(what, 54, end + 20 + 38 * k, font, 28, INK)
                ui.text(n, 668, end + 20 + 38 * k, font, wide, RED if (r["score"], total)[k] < 0 else INK, "midright")
        note = "A tie at the top: another hand decides." if game.winner is None and max(game.totals) >= game.target else self.praise
        ui.text(ui.fit(note, "bold", 26, 640), W / 2, y + h - 150, "bold", 26, RED, "center")
        if ui.button((40, y + h - 118, 230, 92), self.leave_label, ink=True, size=29, key=BACK):
            self.leave_result()
        elif not self.decides:
            ui.text(ui.fit(f"Waiting for {self.wire.runner}…", "ui", 28, 390), 480, y + h - 72, "ui", 28, FADED, "center")
        elif ui.button((286, y + h - 118, 394, 92), "Play again" if game.winners else "Next hand", primary=True, size=36):
            self.play_again() if game.winners else self.next_hand()

    def draw_help(self):
        draw_spades_help(self.app)


class OnlineLobby(RummyOptions, Lobby):
    POKER, BONES, TRICKS = HoldemOptions, DominoOptions, SpadesOptions

    def draw(self):
        ui = self.ui
        ui.wood()
        where = self.where
        if where == "room":
            ui.text(GAMES[self.wire.game], 34, 50, "display", 56)
            size = 25
            while size > 20 and ui.width(self.about, "ui", size) > 450:
                size -= 1
            ui.text(ui.fit(self.about, "ui", size, 450), 36, 98, "ui", size, SOFT)
        else:
            ui.text("Play online", 34, 74, "display", 72)
        getattr(self, f"draw_{where}")()
        if self.app.scene is self and self.message and self.where == where and where != "off":
            lines = ui.wrap(self.message, "bold", 27, 660)[:3]
            for i, line in enumerate(lines):
                ui.text(line, 30, ui.H - 190 + 36 * (i - (len(lines) - 1) / 2), "bold", 27, BRASS)

    def draw_face(self, x, y, name, body, pips):
        self.ui.face(x, y, 54, self.wire.looks.get(name, (body, pips, "")))

    def box(self, label, y, thing, name, limit, hint="", color=INK):
        """A labelled text box for thing.name; passwords as dots."""
        ui, cfg = self.ui, self.app.settings
        text, secret = getattr(thing, name), name in ("password", "other")
        ui.text(label, 50, y, "bold", 28, color)
        if ui.field((50, y + 24, 620, 78), "•" * len(text) if secret else text, hint):
            def then(typed):
                typed = "".join(c for c in typed if c.isprintable())[:limit]
                setattr(thing, name, typed if secret else typed.strip().lower() if name in ("server", "code") else typed.strip())
                if not secret:
                    cfg.save()
            ui.ask(label, "" if secret else text, limit, then, secret)

    def draw_door(self):
        ui, cfg = self.ui, self.app.settings
        busy = self.wire is not None
        for k, (label, new) in enumerate((("I have an account", False), ("I am new here", True))):
            if ui.button((20 + 344 * k, 126, 336, 76), label, not busy, self.new == new, 28) and self.new != new:
                self.new, self.note = new, ""
        rows = [("Name", cfg, "user", 12, "what the others see"),
                ("Password", self, "password", 100, "at least 8 characters" if self.new else "")]
        if self.new:
            rows.append(("Family code", cfg, "code", 100, "only needed this once"))
        rows.append(("Server address", cfg, "server", 100, "game.example.com"))
        pitch = min(134, (ui.H - 246 - 326) / 4)
        ui.paper((20, 216, 680, 30 + pitch * len(rows) + 100))
        spots = [(label, 262 + pitch * i, thing, name, limit, hint) for i, (label, thing, name, limit, hint) in enumerate(rows)]
        for spot in spots:
            if busy:
                held, ui.click = ui.click, None
                self.box(*spot)
                ui.click = held
            else:
                self.box(*spot)
        y = 262 + pitch * len(rows)
        if in_the_open(cfg.server):
            ui.text("Not encrypted: use this address at home only.", 50, y + 10, "bold", 25, RED)
        else:
            ui.text("Use a password that you use nowhere else." if self.new else
                    "This phone then stays signed in.", 50, y + 10, "ui", 26, FADED)
        ui.text("Ask whoever runs the server for the address" + (" and code." if self.new else "."),
                50, y + 46, "ui", 24, FADED)
        if ui.button((20, ui.H - 122, 300, 96), "Cancel" if busy else "Back", key=BACK, size=32):
            self.app.hang_up() if busy else self.back()
        elif ui.button((336, ui.H - 122, 364, 96), "Make account" if self.new else "Sign in", self.ready, True, 36):
            self.sign_in()

    def draw_off(self):
        ui = self.ui
        ui.paper((20, 150, 680, 380))
        ui.text("Not connected", 50, 220, "handb", 38, INK)
        for i, line in enumerate(ui.wrap(self.note or "You are not connected to the server.", "ui", 29, 620)[:5]):
            ui.text(line, 50, 290 + 42 * i, "ui", 29, INK)
        if ui.button((20, 560, 336, 96), "Sign out", size=32):
            self.sign_out()
        elif ui.button((364, 560, 336, 96), "Connect", True, True, 36):
            self.connect()
        elif ui.button((20, ui.H - 122, 680, 96), "Back", key=BACK, size=32):
            self.back()

    def draw_account(self):
        ui, cfg = self.ui, self.app.settings
        ui.paper((20, 130, 680, 500))
        ui.text("Change your password", 50, 196, "handb", 36, INK)
        self.box("Current password", 256, self, "password", 100)
        self.box("New password", 392, self, "other", 100, "at least 8 characters")
        ui.text("Your other devices will have to sign in again.", 50, 530, "ui", 26, FADED)
        ui.text("Forgot it? Whoever runs the server can help.", 50, 566, "ui", 26, FADED)
        ui.text(ui.fit(f"Signed in as {cfg.user}", "bold", 30, 420), 36, 814, "bold", 30)
        ui.text(ui.fit(cfg.server, "ui", 26, 420), 36, 854, "ui", 26, SOFT)
        if self.can_choose:
            ui.tray((20, 900, 680, 160))
            ui.face(102, 980, 96, self.my_look)
            ui.text("Next to your name", 176, 946, "ui", 25, PALE)
            if ui.button((176, 970, 494, 68), f"Avatar: {cfg.face_name}", size=28):
                self.choose_face()
        if ui.button((20, 654, 680, 96), "Change password", bool(self.password and self.other) and self.wire.on, True, 34):
            self.change_password()
        elif ui.button((480, 790, 220, 84), "Sign out"):
            self.sign_out()
        elif ui.button((20, ui.H - 122, 680, 96), "Back", key=BACK, size=32):
            self.view = self.password = self.other = ""

    def draw_new(self):
        ui, cfg = self.ui, self.app.settings
        ui.paper((20, 130, 680, 340))
        ui.text(ui.fit(f"New game with {self.guest}" if self.guest else "New game", "handb", 38, 620), 50, 190, "handb", 38, INK)
        games, chosen, options = self.games, self.game, None
        across = len(games) if len(games) < 4 else 2 if len(games) == 4 else 3
        wide, high = 632 / across, 110 if across == len(games) else 62
        for k, (game, title, line) in enumerate(games):
            if ui.button((44 + wide * (k % across), (250 if high > 62 else 236) + 70 * (k // across), wide - 10, high), title, primary=chosen == game, ink=chosen != game, size=42 if high > 62 else 34):
                cfg.game = game
            if chosen == game:
                ui.text(ui.fit(line, "ui", 25, 620), W / 2, 396, "ui", 25, FADED, "center")
        if chosen == "rummy":
            self.draw_options(494)
        elif chosen == "holdem":
            options = self.poker
            options.draw_options(494)
        elif chosen == "domino":
            options = self.bones
            options.draw_options(494)
        elif chosen == "spades":
            options = self.tricks
            options.draw_options(494)
        else:
            ui.tray((20, 494, 680, 408))
            ui.text("House rules", 50, 552, "display", 40)
            ui.text("On, as you set them under 10,000." if cfg.rules.house else "Off. You can turn them on under 10,000.",
                    50, 612, "ui", 28, PALE)
            ui.line(50, 660, 670, 660, (44, 112, 106), 3)
            ui.text("Computer players", 50, 706, "display", 40)
            self.draw_levels(44, 746, 204, 72, 10, 29)
            ui.text(ai.STYLES[cfg.rules.level], 50, 852, "ui", 25, PALE)
        if ui.button((20, ui.H - 122, 300, 96), "Back", key=BACK, size=32):
            self.view, self.guest = "", None
        elif ui.button((336, ui.H - 122, 364, 96), "Invite and open" if self.guest else "Open game", self.wire.on and (not options or options.affordable), True, 36):
            self.new_game()

    @property
    def draw_help(self):
        game = self.wire and self.wire.room is not None and self.wire.game
        found = {"rummy": draw_help, "holdem": draw_holdem_help, "domino": draw_domino_help, "spades": draw_spades_help}.get(game)
        return (lambda: found(self.app)) if found else None

    def draw_people(self, top, most):
        """Who is online, each with a button to invite them. Returns where the page ends."""
        ui, wire = self.ui, self.wire
        others = self.others
        shown, more = self.page("people", others, most)
        end = top + 88 + 76 * max(1, len(shown))
        ui.paper((20, top, 680, end - top))
        ui.text("Online now", 50, top + 52, "handb", 36, INK)
        if more and ui.button((560, top + 22, 116, 60), "More", ink=True, size=27):
            self.turn("people")
        if not others and wire.on:
            ui.text("Nobody else right now.", 50, top + 114, "ui", 28, FADED)
        for i, p in enumerate(shown):
            y = top + 122 + 76 * i
            self.draw_face(74, y, p["name"], p["body"], p["pips"])
            ui.text(p["name"], 112, y - 14, "handb", 30, INK)
            ui.text(STATES.get(p["state"], ""), 114, y + 20, "ui", 23, FADED)
            label, able = self.invite_button(p)
            if ui.button((530, y - 32, 146, 64), label, able, size=28, ink=True):
                self.invite(p["name"])
        return end

    def draw_talk(self, lines, top, bottom, empty, say):
        ui, wire = self.ui, self.wire
        if lines:
            ui.chat(lines, 48, bottom - 106, 624, bottom - 116 - top, 28, CREAM, PALE, wire.looks)
        else:
            for i, line in enumerate(ui.wrap(empty, "ui", 27, 620)):
                ui.text(line, 50, top + 26 + 36 * i, "ui", 27, PALE)
        room = 82 if ui.emotes else 0
        if room and ui.emotes.button((604, bottom - 96, 72, 72), "room" if wire.room is not None else "hall"):
            return
        if ui.field((44, bottom - 96, 632 - room, 72), "", "Say something") and wire.on:
            ui.ask("Say something", "", 200, say)

    def draw_hall(self):
        ui, wire = self.ui, self.wire
        tall = ui.H > 1450                          # room for one more of everything
        if ui.button((500, 34, 200, 72), "Account", size=28):
            self.view = "account"
            return
        end = self.draw_people(124, 4 if tall else 3)
        bottom = ui.H - 226
        ui.tray((20, end + 14, 680, bottom - end - 14))
        top = end + 34
        ui.text("Games", 50, top + 36, "display", 40)
        shown, more = self.page("rooms", wire.rooms, 3 if tall else 2)
        if more and ui.button((560, top + 6, 116, 58), "More", size=27):
            self.turn("rooms")
        ui.line(50, top + 70, 670, top + 70, (44, 112, 106), 3)
        if not wire.rooms:
            ui.text("None right now. Start one, or invite someone.", 50, top + 104, "ui", 27, PALE)
        for i, room in enumerate(shown):
            y = top + 116 + 84 * i
            who, state, label = self.room_lines(room)
            ui.text(ui.fit(who, "bold", 29, 440), 50, y - 17, "bold", 29)
            ui.text(ui.fit(state, "ui", 24, 450), 50, y + 19, "ui", 24, PALE)
            look_on = room["watch"] and not room["mine"]
            if ui.button((512, y - 34, 164, 68), "Watch" if look_on else label, wire.on and (room["open"] or room["mine"] or look_on), True, 29):
                wire.watch(room["room"]) if look_on else wire.join(room["room"])
        line = top + (74 + 84 * len(shown) if shown else 140)
        ui.line(50, line, 670, line, (44, 112, 106), 3)
        self.draw_talk(wire.hall_chat, line + 8, bottom, "Everyone who is online can read what you say here.", wire.talk)
        if ui.button((20, ui.H - 122, 300, 96), "Back", key=BACK, size=32):
            self.back()
        elif ui.button((336, ui.H - 122, 364, 96), "New game", wire.on, True, 36):
            self.choose_game()

    def draw_room(self):
        ui, wire = self.ui, self.wire
        n = len(wire.players)
        inviting = self.view == "people"
        if inviting:
            end = self.draw_people(120, 5) - 10
        else:
            pitch, more = 72, not wire.full
            end = 150 + pitch * (n + 1)
            ui.paper((20, 120, 680, end - 110 + 80 * bool(self.sides)))
            # Above the list, so that they do not move under a finger when someone joins.
            if ui.button((44, 148, 308 if wire.runs else 632, 62), "Invite someone", more and wire.on, ink=True, size=27):
                self.view = "people"
            if wire.runs and ui.button((368, 148, 308, 62), "Add computer", more and wire.on, ink=True, size=27):
                self.add_computer()
            for i, (name, cpu, body, pips, _) in enumerate(wire.players):
                y = 256 + pitch * i
                if cpu:
                    ui.face(74, y, 54, (body, pips, ""))
                else:
                    self.draw_face(74, y, name, body, pips)
                ui.text(name, 116, y, "handb", 33, INK)
                ui.line(44, y + 35, 676, y + 35, PAPER_LINE, 2)
                if i == wire.you and self.can_choose and ui.button((350, y - 30, 150, 60), "Avatar", wire.on, size=26, ink=True):
                    self.choose_face()
                ui.text(self.seat_note(i), 590 if wire.runs else 670, y, "ui", 26, FADED, "midright")
                if wire.runs and i != wire.you and ui.button((606, y - 31, 68, 62), "×", wire.on, size=36, ink=True):
                    wire.say(t="kick", seat=i)
            if self.sides:
                for k, pair in enumerate(self.sides):
                    ui.text(ui.fit(pair, "hand", 27, 380), 50, end + 20 + 38 * k, "hand", 27, INK)
                if wire.runs and wire.full and ui.button((436, end + 6, 240, 66), "Change partners", wire.on, size=26, ink=True):
                    wire.say(t="swap")
                end += 80
        bottom = ui.H - 226
        ui.tray((20, end + 24, 680, bottom - end - 24))
        self.draw_talk(wire.chat, end + 44, bottom, "Only the players in this game can read what you say here.", wire.talk)
        if inviting:
            if ui.button((20, ui.H - 122, 680, 96), "Done", size=34, key=BACK):
                self.view = ""
            return
        if ui.button((500, 34, 200, 72), "Scoring" if wire.game == "dice" else "Rules", size=28):
            self.app.overlay = "scoring"
        elif ui.button((20, ui.H - 122, 300 if wire.runs else 680, 96), "Leave", size=32, key=BACK):
            wire.leave()
        elif wire.runs:
            if ui.button((336, ui.H - 122, 364, 96), "Start game", self.enough and wire.on, True, 36):
                wire.say(t="start")
        elif not self.message:
            ui.text(f"Waiting for {wire.runner} to start…", W / 2, ui.H - 176, "bold", 30, BRASS, "center")


# ---- the app -----------------------------------------------------------------------------
class Phone(A.App):
    TABLES = {"rummy": RummyTable, "holdem": HoldemTable, "domino": DominoTable, "spades": SpadesTable}
    help_hands = False                  # which page of the rules of Hold 'Em is open

    def __init__(self, platform, size=(1080, 2340, 0, 0)):
        self.platform = platform
        self.ui = Screen(platform)
        self.ui.fit_to(*size)
        self.settings = A.Settings()
        self.ui.skins = Skins(self.settings, A.settings_path().with_name("skins"), self.load_skin)
        self.ui.emotes = Emotes(self, Emojis(A.settings_path().with_name("emojis")))
        self.sounds = Sounds(self.settings, platform)
        self.ui.on_tap = lambda: self.sounds.play("tap")
        self.records = Records(A.settings_path().with_name("records.json"))
        self.updater = update.Updater()
        self.back, self.sure = None, False
        self.overlay, self.running = None, True
        self.scene, self.asleep = Home(self), False
        self.go_online()

    def load_skin(self, skin, path):
        """Android keeps the picture; here its name is enough."""
        return skin if self.platform.skin(skin, str(path)) else None

    def go_home(self):
        self.overlay, self.scene = None, Home(self)

    def go_setup(self):
        self.overlay, self.scene = None, Setup(self)

    def go_table(self, wire=None):
        self.overlay = None
        self.scene = self.TABLES[wire.game].online(self, wire) if wire and wire.game in self.TABLES else Table(self, wire)
        self.introduce()

    def go_rummy(self):
        self.overlay, self.scene = None, RummySetup(self)

    def go_holdem(self):
        self.overlay, self.scene = None, HoldemSetup(self)

    def go_domino(self):
        self.overlay, self.scene = None, DominoSetup(self)

    def go_spades(self):
        self.overlay, self.scene = None, SpadesSetup(self)

    def go_lobby(self, note=""):
        self.overlay, self.scene = None, OnlineLobby(self, note)

    def nudge(self):
        self.platform.buzz(True)

    def show_notice(self, text, alpha):
        ui = self.ui
        text = ui.fit(text, "bold", 28, 600)
        w = ui.width(text, "bold", 28) + 60
        ui.box((W / 2 - w / 2, 8, w, 62), PAPER, 31, (150, 48, 40), 3, alpha)
        ui.text(text, W / 2, 38, "bold", 28, INK, "center", alpha)

    def awake(self, on):
        """The others see "away" while the phone shows something else."""
        self.asleep = not on
        if self.line:
            self.line.say(t="here", on=on)

    # -- one frame --
    def tick(self, dt, w, h, top, bottom, events=""):
        """events: lines of down/move x y, up, tap x y, back, shake, text <typed>, failed <why>."""
        ui = self.ui
        ui.fit_to(w, h, top, bottom)
        ui.out, ui.click, ui.keys, ui.typed, ui.down = [], None, [], "", False
        for line in events.split("\n"):
            kind, _, rest = line.partition(" ")
            if kind in ("down", "move", "tap"):
                spot = ui.page([float(v) for v in rest.split()])
                ui.mouse = spot
                if kind == "tap":
                    ui.click, ui.held = spot, False
                else:
                    ui.held, ui.down = True, ui.down or kind == "down"
            elif kind == "up":
                ui.held = False
            elif kind == "shake" and isinstance(self.scene, A.Table) and not self.overlay:
                self.scene.jolt()
            elif kind == "back":
                ui.keys.append(pygame.K_ESCAPE)
            elif kind == "text" and ui.waiting:
                then, ui.waiting = ui.waiting, None
                then(rest)
            elif kind == "failed" and self.updater.release:
                self.updater.problem, self.overlay = rest, "update"
        if self.asleep:
            self.awake(True)
        self.frame(min(.05, dt))
        if ui.keys:                         # nothing on this screen wanted Back
            self.platform.leave()
        if not ui.held:
            ui.mouse = -1, -1
        return "\n".join(ui.out)

    def pause(self):
        self.settings.save()
        self.awake(False)

    # -- overlays --
    def close_button(self, label="Close", y=None):
        if self.ui.button((60, (y or self.ui.H - 130), 600, 88), label, primary=True, size=34, key=BACK):
            self.overlay = None
            return True
        return False

    def draw_overlay(self, dt):
        ui = self.ui
        if self.overlay in ("prize", "gift"):
            (self.draw_prize if self.overlay == "prize" else self.draw_gift)(dt)
            return
        ui.shade(150)
        if self.overlay == "emojis":
            ui.emotes.draw_picker()
        elif self.overlay == "dice":
            self.scene.draw_picker(dt)
        elif self.overlay == "records":
            self.draw_records()
        elif self.overlay == "update":
            self.draw_update()
        elif self.overlay == "invite":
            self.draw_invite()
        elif self.overlay == "pad":
            self.scene.draw_pad()
            self.close_button()
        elif self.overlay == "scoring":
            self.draw_scoring()
        elif self.overlay == "months":
            self.scene.draw_months()
        elif self.overlay == "chat":
            self.draw_chat()
        else:
            self.draw_menu()

    def draw_scoring(self):
        if getattr(self.scene, "draw_help", None):
            self.scene.draw_help()
            return
        ui, lines = self.ui, scoring_lines(self.scene.rules)
        h = 250 + 66 * len(lines)
        y = max(10, ui.H / 2 - h / 2)
        ui.paper((30, y, 660, h))
        ui.text("Scoring", 60, y + 66, "handb", 44, INK)
        ui.text("in a single throw", 660, y + 70, "hand", 26, FADED, "midright")
        for i, (what, points) in enumerate(lines):
            cy = y + 142 + 66 * i
            room = 590 - ui.width(points, "bold", 26)
            size = 27
            while ui.width(what, "ui", size) > room:
                size -= 1
            ui.text(what, 60, cy, "ui", size, INK)
            ui.text(points, 660, cy, "bold", 26, INK, "midright")
            ui.line(60, cy + 32, 660, cy + 32, (218, 209, 186), 2)
        self.close_button("Back", y + h - 112)

    def draw_menu(self):
        ui, scene, cfg = self.ui, self.scene, self.settings
        wire = scene.wire
        items = [("Resume", "resume"), ("Scoring", "scoring"), ("Records", "records"),
                 (f"Sound: {'on' if cfg.sound else 'off'}", "sound"), (f"Busts on pad: {BUSTS[cfg.busts]}", "busts")]
        if isinstance(scene, rummy_table.CardTable):        # that is about 10,000
            items = [("Rules", "scoring") if item[1] == "scoring" else item for item in items if item[1] != "busts"]
        if wire and wire.runs:
            items.append(("End game for everyone", "end"))
        items.append(("Stop watching" if wire and wire.watching else "Leave game" if wire else "End game, change setup", "leave"))
        full = 150 + 112 * len(items)
        y, chosen = (ui.H - full) / 2, None
        ui.paper((60, y, 600, full))
        ui.text("Menu" if wire else "Paused", W / 2, y + 74, "display", 56, INK, "center")
        for k, (label, what) in enumerate(items):
            first = k == 0
            if ui.button((100, y + 130 + 112 * k, 520, 92), label, primary=first, ink=not first,
                         size=34 if first else 32, key=BACK if first else None):
                chosen = what
        if chosen == "resume":
            self.overlay = None
        elif chosen == "scoring":
            self.overlay = "scoring"
        elif chosen == "records":
            self.show_records("menu")
        elif chosen == "sound":
            cfg.sound = not cfg.sound
            cfg.save()
        elif chosen == "busts":
            styles = list(BUSTS)
            cfg.busts = styles[(styles.index(cfg.busts) + 1) % len(styles)]
            cfg.save()
        elif chosen == "end":
            scene.end_for_all()
        elif chosen == "leave":
            scene.quit_game()

    def draw_chat(self):
        """Who is here and what they say, over the table: in this game, or in the lobby."""
        ui, wire = self.ui, self.scene.wire
        line = wire or self.line
        if not line:
            self.overlay = None
            return
        ui.paper((20, 30, 680, ui.H - 60))
        if not wire:
            self.in_hall = True
        elif not self.halls:
            self.in_hall = False
        if wire and self.halls:
            for k, (label, hall, new) in enumerate((("This game", False, line.unread), ("Lobby", True, line.hall_unread))):
                on = self.in_hall == hall
                if ui.button((44 + 320 * k, 62, 312, 66), f"{label} ({new})" if new and not on else label, primary=on, ink=not on, size=28):
                    self.in_hall = hall
        else:
            ui.text("In this room" if wire else "In the lobby", 50, 92, "handb", 42, INK)
        line.read(self.in_hall)
        if self.in_hall:
            names, top = [p["name"] for p in line.people], 158
            for row in ui.wrap("Online: " + ", ".join(names) if names else "Nobody else is online right now.", "ui", 26, 620)[:3]:
                ui.text(row, 50, top, "ui", 26, FADED)
                top += 36
        else:
            top = self.draw_players(170)
        bottom, lines = ui.H - 250, line.hall_chat if self.in_hall else line.chat
        ui.line(50, top, 670, top, PAPER_LINE, 3)
        if lines:
            ui.chat(lines, 50, bottom, 620, bottom - top - 10, 30, INK, FADED, line.looks)
        else:
            ui.text("Nobody has said anything yet.", 50, top + 44, "ui", 28, FADED)
        room = 90 if ui.emotes else 0
        if room and ui.emotes.button((590, bottom + 10, 80, 80), "hall" if self.in_hall else "room"):
            return
        if ui.field((50, bottom + 10, 620 - room, 80), "", "Say something") and line.on:
            ui.ask("Say something", "", 200, lambda text, hall=self.in_hall: line.talk(text, hall))
        self.close_button("Back to game")

    def draw_players(self, top):
        """Everyone in this game, and who is watching. Returns where that ends."""
        ui, scene, wire = self.ui, self.scene, self.scene.wire
        for i, (name, cpu, body, pips, here) in enumerate(wire.players):
            y = top + 66 * i
            ui.face(74, y, 50, (body, pips, "") if cpu else wire.looks.get(name, (body, pips, "")))
            ui.text(name, 114, y, "handb", 32, INK)
            sure, may = scene.kick == i, wire.runs and here and not cpu and i != wire.you
            what = "computer" if cpu else "you" if i == wire.you else "" if here else "away"
            ui.text(what, 670, y, "ui", 27, FADED, "midright")
            if may and ui.button((490 if sure else 604, y - 30, 182 if sure else 68, 60), "Remove?" if sure else "×",
                                 size=28 if sure else 36, ink=True):
                if sure:
                    wire.say(t="kick", seat=i)
                scene.kick = None if sure else i
        top += 66 * len(wire.players) - 28
        if wire.watchers:
            ui.text(ui.fit("Watching: " + ", ".join(wire.watchers), "ui", 25, 620), 50, top + 12, "ui", 25, FADED)
            top += 40
        return top

    def draw_records(self):
        ui, book = self.ui, self.records
        kinds = PAGES[self.book][1]
        pitch = min(116, (ui.H - 340) / len(kinds))
        h = 320 + pitch * len(kinds)
        y = (ui.H - h) / 2
        ui.paper((20, y, 680, h))
        ui.text("Records", 50, y + 62, "handb", 44, INK)
        ui.text("set by people only", 670, y + 66, "hand", 25, FADED, "midright")
        self.turn_page((50, y + 104, 116, 68), 21)
        for i, (kind, (title, _)) in enumerate(kinds.items()):
            cy = y + 188 + pitch * (i + .5)
            ui.line(50, cy + pitch / 2 - 2, 670, cy + pitch / 2 - 2, (218, 209, 186), 2)
            ui.text(title, 50, cy - 20, "bold", 29, INK)
            best = book.best.get(kind)
            if not best:
                ui.text("not set yet", 50, cy + 20, "hand", 24, FADED)
                continue
            ui.text(shown(kind, best["value"]), 670, cy - 18, "handb", 36, INK, "midright")
            when = best["date"]
            ui.text(when, 670, cy + 22, "ui", 23, FADED, "midright")
            ui.text(ui.fit(f"{best['name']}: {best['detail']}" if best["detail"] else best["name"], "hand", 24, 470),
                    50, cy + 20, "hand", 24, INK)
        if ui.button((50, y + h - 112, 300, 84), "Tap again to clear" if self.sure else "Clear records",
                     any(k in book.best for k in kinds), ink=True):
            if self.sure:
                book.clear(kinds)
            self.sure = not self.sure
        if ui.button((370, y + h - 112, 300, 84), "Back", primary=True, size=32, key=BACK):
            self.overlay = self.back

    def draw_invite(self):
        ui, asked = self.ui, self.invite_text()
        if not asked:
            self.overlay = None
            return
        title, lines, ready = asked
        y = ui.H / 2 - 210
        ui.paper((30, y, 660, 420))
        size = 42
        while ui.width(title, "handb", size) > 590:
            size -= 1
        ui.text(title, W / 2, y + 96, "handb", size, INK, "center")
        for i, line in enumerate(lines):
            ui.text(ui.fit(line, "ui", 28, 600), W / 2, y + 170 + 44 * i, "ui", 28, FADED, "center")
        if ui.button((60, y + 288, 230, 100), "Not now", ready, size=32, ink=True, key=BACK):
            self.answer_invite(False)
        elif ui.button((306, y + 288, 354, 100), "Join", ready, True, 40):
            self.answer_invite(True)

    def draw_update(self):
        ui, up = self.ui, self.updater
        version, _, size, _ = up.release
        loading = up.job and not up.problem
        y = ui.H / 2 - 330
        ui.paper((30, y, 660, 660))
        ui.text("Update available", 66, y + 74, "handb", 46, INK)
        for i, (what, value) in enumerate((("New version", version), ("Your version", VERSION),
                                           ("Download", f"{size / 1e6:.0f} MB from GitHub"))):
            cy = y + 170 + 64 * i
            ui.text(what, 66, cy, "ui", 30, FADED)
            ui.text(value, 654, cy, "bold", 30, INK, "midright")
            ui.line(66, cy + 32, 654, cy + 32, PAPER_LINE, 2)
        if loading:
            share = up.got / size
            ui.box((66, y + 384, 588, 36), (222, 211, 184), 18)
            ui.box((66, y + 384, max(36, 588 * share), 36), BRASS, 18)
            ui.text(f"Downloading… {100 * share:.0f}%", 66, y + 460, "ui", 28, INK)
        elif up.problem:
            for i, line in enumerate(up.problem.split(". ", 1)):
                ui.text(ui.fit(line.rstrip(".") + ".", "bold", 27, 588), 66, y + 390 + 40 * i, "bold", 27, RED)
        else:
            ui.text("Android will ask you to confirm the install.", 66, y + 390, "ui", 27, INK)
            ui.text("Your players, rules and records are kept.", 66, y + 430, "ui", 27, INK)
        if not loading and ui.button((66, y + 530, 330, 96), "Try again" if up.problem else "Update now",
                                     primary=True, size=34):
            up.download()
        elif ui.button((412, y + 530, 242, 96), "Cancel" if loading else "Not now", size=30, ink=True, key=BACK):
            up.reset()
            self.overlay = None
        elif up.package:
            # By way of a file: some phones give an app less memory than this takes.
            file = A.settings_path().with_name("update.apk")
            self.settings.save()
            try:
                file.write_bytes(up.package)
            except OSError:
                up.reset()
                up.problem = "The update could not be saved. Is the phone's storage full?"
                return
            up.reset()
            self.overlay = None
            self.platform.install(str(file))    # a refusal comes back as a "failed" event


def start(platform, folder, check, updates=""):
    """Called once by the Android side. updates: where to look instead of GitHub, for tests."""
    os.environ["APPDATA"] = str(Path(str(folder)))
    update.ASSET, update.HEAD = "TenThousand.apk", b"PK"
    if updates:
        update.LATEST, update.FILES = f"{updates}latest", f"{updates}files/"
    phone = Phone(platform)
    if check or updates:
        phone.updater.check()
    return phone
