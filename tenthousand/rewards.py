"""The sets that can be won: for each game and level a picture for the back of cards, one for dice and one for next
to one's name, and in Dominoes and Spades one for the back of the tiles. The server keeps who has won what (wins.py).

Drawn with what the PC (ui.UI) and the phone (mobile.Screen) can do alike, like show.py."""
import pygame

from .domino_match import CLASSIC
from .net import PARTS, REWARDED, SETS, WITH_BONE
from .rules import LEVELS
from .show import METAL
from .ui import BRASS, FELT_DARK, SOFT

NAMES = {"dice": "10,000", "rummy": "Rummy", "holdem": "Hold ’Em", "domino": "Dominoes", "spades": "Spades"}
MARK = dict(zip(LEVELS, (METAL[3], METAL[2], METAL[1])))        # bronze, silver and gold
PALE = (158, 196, 188)


class Rewards:
    wire = focus = None
    game = "holdem"                             # whose sets are on a phone's screen

    def __init__(self, app):
        self.app, self.ui = app, app.ui
        self.pictures = {}
        won = [SETS[s][0] for s in app.settings.won]
        self.game = won[-1] if won else self.game

    def update(self, dt):
        pass

    @property
    def tall(self):
        return getattr(self.ui, "H", None)

    @property
    def cells(self):
        """[(set, where it is)] of those on the screen."""
        if self.tall:
            h = min(330, (self.tall - 400) / 3)
            return [(f"{self.game}-{level}", (20, 260 + (h + 10) * k, 680, h)) for k, level in enumerate(LEVELS)]
        return [(f"{game}-{level}", (58 + 234.5 * i, 184 + 178 * k, 226, 168)) for i, game in enumerate(REWARDED) for k, level in enumerate(LEVELS)]

    @property
    def hint(self):
        cfg = self.app.settings
        if not cfg.token:
            return "Sign in under Play online, then every win against the computer counts."
        return "Beat the computer once to win its set. Choose a picture to use it, or to take it off."

    def draw(self):
        ui, tall = self.ui, self.tall
        if tall:
            ui.wood()
            ui.text("Rewards", 34, 70, "display", 72)
            for k, line in enumerate(ui.wrap(self.hint, "ui", 25, 650)[:2]):
                ui.text(line, 36, 122 + 32 * k, "ui", 25, SOFT)
            for k, (game, name) in enumerate(NAMES.items()):
                if ui.button((20 + 137.5 * k, 184, 130, 64), name, primary=self.game == game, size=23):
                    self.game = game
        else:
            ui.screen.blit(self.app.backdrop("wood"), (0, 0))
            ui.text("Rewards", 58, 62, "display", 56)
            ui.text(self.hint, 60, 108, "ui", 19, SOFT)
            for k, name in enumerate(NAMES.values()):
                ui.text(name, 171 + 234.5 * k, 154, "display", 28, anchor="center")
        for s, r in self.cells:
            self.draw_set(s, r)
        if ui.button((20, tall - 104, 680, 84) if tall else (58, 734, 160, 48), "Back", size=32 if tall else 18, key=(pygame.K_ESCAPE,)):
            self.app.go_home()

    def draw_set(self, s, r):
        ui, cfg, (x, y, w, h) = self.ui, self.app.settings, r
        big, level = bool(self.tall), SETS[s][1]
        won, there = s in cfg.won, s in cfg.sets
        ui.box(r, FELT_DARK if won else (28, 24, 26), 14, MARK[level] if won else (74, 60, 52), 2)
        size = 27 if big else 17
        top = y + size * 1.25
        ui.text(level.title(), x + size * .8, top, "bold", size * 1.1, MARK[level])
        pieces = cfg.pieces(s) if won else []
        if pieces:
            on = all(cfg.wears(use, skin) for use, skin in pieces)
            bw, bh = (190, 50) if big else (100, 30)
            if ui.button((x + w - bw - 8, y + 8, bw, bh), "Take off" if on else "Use all", primary=not on, size=size * .9):
                for use, skin in pieces:
                    cfg.put_on(use, "" if on else skin)
                self.changed()
        else:
            text = ("Won! Its pictures come soon" if big else "won, pictures soon") if won else "coming soon" if cfg.sets and not there else f"beat {'an' if level == 'easy' else 'a'} {level} computer" if big else "not won yet"
            ui.text(ui.fit(text, "ui", size * .95, w - size * 2.2 - ui.width(level.title(), "bold", size * 1.1)), x + w - size * .8, top, "ui", size * .95, PALE if won else SOFT, "midright")
        above = size * 2.6
        room = h - above - 10
        parts = [use for use in PARTS if use != "bone" or SETS[s][0] in WITH_BONE or use in dict(pieces)]
        pitch = w * .96 / len(parts)
        for k, use in enumerate(parts):
            cx, cy = x + w * .02 + pitch * (k + .5), y + above + room / 2
            skin = dict(pieces).get(use)
            spot = (cx - pitch * .47, y + above, pitch * .94, room)
            if skin and cfg.wears(use, skin):
                ui.box(spot, (40, 104, 96), 10, BRASS, 3)
            elif skin and ui.over(spot):
                ui.box(spot, (28, 80, 76), 10)
            size_ = min(room - 12, pitch * (.86 if len(parts) < 4 else .94))
            if skin and self.ui.skins.get(skin):
                self.draw_piece(use, skin, cx, cy, size_)
            else:
                pw, ph = {"cards": (size_ * .7, size_ * .98), "bone": (size_ * .5, size_)}.get(use, (size_ * .8, size_ * .8))
                radius = ph / 2 if use == "face" else ph * (.08 if use in ("cards", "bone") else .2)
                ui.box((cx - pw / 2, cy - ph / 2, pw, ph), (52, 45, 46), radius, (84, 72, 66), 2)
                ui.text("?", cx, cy, "display", size_ * .5, (112, 98, 90), "center")
            if skin and ui.clicked(spot):
                ui.on_tap()
                cfg.put_on(use, "" if cfg.wears(use, skin) else skin)
                self.changed()

    def draw_piece(self, use, skin, x, y, size):
        """With its middle at x, y."""
        ui = self.ui
        if use == "bone":
            ui.bone(None, CLASSIC, x, y, size * .5, 0, back=skin)
        elif use != "cards":
            ui.picture("dice", skin, x, y, size)
        elif self.tall:
            ui.card(x - size * .35, y - size * .49, size * .7, None, back=skin)
        else:
            ui.picture("cards", skin, x, y, size * .7)

    def changed(self):
        cfg, line = self.app.settings, self.app.line
        cfg.save()
        if line:
            line.look(*cfg.look)
