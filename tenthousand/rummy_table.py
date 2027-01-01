"""Rummy on the PC: the cards, choosing who plays, and the table."""
import math
import random

import pygame

from . import rummy as R
from . import rummy_ai as ai
from .rummy_match import RummyRules, Seen
from .show import Entry, Podium, Versus, ranked
from .ui import BRASS, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, PAPER_LINE, RED, SOFT, Playing, H

TRAY, FELT = (20, 18, 945, 596), (36, 34, 913, 564)
PAD = (980, 18, 282, 470)
DECK, PATH = (52, 484), (146, 484, 790)             # the path: x, y, width
DOWN = 1.6                                          # seconds before a finished run is turned face down
MID, BIG, BACK = 70, 92, 26                         # widths of cards on the felt, in the hand, held by others
HAND = (30, 663, 920)
RED_SUIT, BLACK_SUIT = (190, 34, 38), (30, 32, 40)
PALE = (158, 196, 188)
RULE = (44, 112, 106)
NAMES = ("Ruby", "Jack", "Pearl", "Duke", "Hazel", "Otto")
TALL = 1.4                                          # height of a card for its width
SUIT_NAMES = R.SUITS
PIPS = {2: [(1, 0), (1, 6)], 3: [(1, 0), (1, 3), (1, 6)], 4: [(0, 0), (2, 0), (0, 6), (2, 6)],
        5: [(0, 0), (2, 0), (1, 3), (0, 6), (2, 6)], 6: [(0, 0), (2, 0), (0, 3), (2, 3), (0, 6), (2, 6)],
        7: [(0, 0), (2, 0), (1, 1.5), (0, 3), (2, 3), (0, 6), (2, 6)],
        8: [(0, 0), (2, 0), (1, 1.5), (0, 3), (2, 3), (1, 4.5), (0, 6), (2, 6)],
        9: [(0, 0), (2, 0), (0, 2), (2, 2), (1, 3), (0, 4), (2, 4), (0, 6), (2, 6)],
        10: [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2), (0, 4), (2, 4), (1, 5), (0, 6), (2, 6)]}
HELP = ("On your turn draw from the deck, or take the top card of the path.",
        "Deeper in the path: you also get every card above the one you pick,",
        "and have to make a run with that one before anything else.",
        "It stays up in your hand: add the cards that go with it.",
        "Lay down runs of 3 or more: a series in one suit, or 3 or 4 of a kind.",
        "Play off of any run on the table. The cards count for you.",
        "Runs that nobody can add to any more are turned face down.",
        "Then discard one card. Whoever discards their last card ends the round.",
        "The top card taken by itself cannot be discarded in the same turn. After",
        "digging deeper you may discard any of the other cards you picked up.",
        "No card left to discard? You float: next turn you draw from the deck,",
        "play that card if it plays, and otherwise discard it and end the round.",
        "Rummy on the board: a discard that plays on the table. Call it first,",
        "before the next discard covers it, and it goes into your pot.",
        "2 to 9 count 5, 10 to K 10, an ace 15, or 5 at the start of a series.",
        "What is left in your hand is taken off your score.",
        "When the deck is empty and nobody can play, the round ends as well.",
        "A tie for the lead means another round, or sudden death if that is on:",
        "pick one of three cards face down. The highest wins, aces high.")
# The same as one text per rule, for a narrower page.
HELP_TEXT = []
for _line in HELP:
    if HELP_TEXT and not HELP_TEXT[-1].endswith("."):
        HELP_TEXT[-1] += " " + _line
    else:
        HELP_TEXT.append(_line)
LEVELS = (("easy", "Plays what it has, and does not look far ahead."),
          ("medium", "Plans its hand, and thinks a little about what others could use."),
          ("hard", "Holds cards that may still play, and remembers pickups."))


def label(card):
    return f"{R.RANKS[R.rank(card)]} of {SUIT_NAMES[R.suit(card)]}"


def kind_of(card):
    """'aces', '7s', 'queens'"""
    r = R.rank(card)
    return {1: "aces", 11: "jacks", 12: "queens", 13: "kings"}.get(r, f"{r}s")


def draw_suit(surface, suit, x, y, size, color):
    """Drawn rather than taken from a font, so that it looks the same everywhere."""
    def at(px, py):
        return x + px * size, y + py * size

    def ball(px, py, r):
        pygame.draw.circle(surface, color, at(px, py), r * size)
    if suit == 3:
        pygame.draw.polygon(surface, color, [at(0, -.52), at(.4, 0), at(0, .52), at(-.4, 0)])
        return
    if suit == 1:
        ball(-.225, -.2, .255), ball(.225, -.2, .255)
        pygame.draw.polygon(surface, color, [at(-.45, -.07), at(0, .5), at(.45, -.07), at(0, -.25)])
        return
    if suit == 0:
        ball(-.225, .1, .24), ball(.225, .1, .24)
        pygame.draw.polygon(surface, color, [at(-.43, -.02), at(0, -.52), at(.43, -.02), at(0, .2)])
    else:
        ball(0, -.25, .235), ball(-.25, .1, .235), ball(.25, .1, .235), ball(0, 0, .15)
    pygame.draw.polygon(surface, color, [at(-.05, 0), at(.05, 0), at(.17, .5), at(-.17, .5)])


class Art:
    """Pictures of cards, kept per size."""
    def __init__(self, ui):
        self.ui, self.kept = ui, {}

    def get(self, card, width, back=""):
        """card None is the back, with the picture called back if we have it. width in pixels."""
        width = max(8, width // 2 * 2)
        picture = self.ui.skins.get(back) if card is None and back else None
        key = card, width, picture
        if key not in self.kept:
            if len(self.kept) > 700:
                self.kept.clear()
            self.kept[key] = self.make(card, width, picture)
        return self.kept[key]

    def make(self, card, w, picture=None):
        k = 3 if w < 130 else 2                 # painted larger, then shrunk: smooth edges
        W, T = w * k, round(w * TALL) * k
        s = pygame.Surface((W, T), pygame.SRCALPHA)
        s.fill((120, 112, 100, 0))
        edge = max(1, round(W * .014))
        pygame.draw.rect(s, (120, 112, 100), s.get_rect(), border_radius=round(W * .09))
        inner = s.get_rect().inflate(-2 * edge, -2 * edge)
        pygame.draw.rect(s, (252, 250, 244), inner, border_radius=round(W * .08))
        if picture:
            sheet = pygame.transform.smoothscale(picture.convert_alpha(), inner.size)
            shape = pygame.Surface(inner.size, pygame.SRCALPHA)
            pygame.draw.rect(shape, (255, 255, 255), shape.get_rect(), border_radius=round(W * .08))
            sheet.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            s.blit(sheet, inner)
        elif card is None:
            panel = s.get_rect().inflate(-W * .13, -W * .13)
            pygame.draw.rect(s, (142, 40, 44), panel, border_radius=round(W * .05))
            step = W * .13
            for i in range(-12, 24):
                for way in (1, -1):
                    a = panel.left + i * step
                    line = pygame.Surface(panel.size, pygame.SRCALPHA)
                    pygame.draw.line(line, (222, 174, 88, 110), (a - panel.left, 0 if way == 1 else panel.h),
                                     (a - panel.left + panel.h, panel.h if way == 1 else 0), max(1, round(W * .012)))
                    s.blit(line, panel)
            pygame.draw.rect(s, (222, 174, 88), panel, max(1, round(W * .018)), border_radius=round(W * .05))
        else:
            self.paint(s, card, W, T)
        return pygame.transform.smoothscale(s, (w, round(w * TALL)))

    def write(self, s, text, font, height, x, y, color, most=None):
        """Text centred at x, y; height in pixels, narrowed to most."""
        img = self.ui.font(font, height / self.ui.s).render(text, True, color)
        img = img.subsurface(img.get_bounding_rect())
        if most and img.get_width() > most:
            img = pygame.transform.smoothscale(img, (round(most), img.get_height()))
        s.blit(img, img.get_rect(center=(round(x), round(y))))

    def joker(self, s, big, W, T):
        """The two highest spades of a deck with jokers: a fool's cap, in colors for the big one."""
        ink = RED_SUIT if big else BLACK_SUIT
        horns = ((198, 40, 44), (222, 166, 58), (48, 96, 176)) if big else ((70, 72, 82), (130, 132, 142), (70, 72, 82))
        corner = pygame.Surface((W, T), pygame.SRCALPHA)
        for k, letter in enumerate("JOKER"):
            self.write(corner, letter, "bold", W * .105, W * .13, W * (.14 + .135 * k), ink)
        draw_suit(corner, 0, W * .13, W * .86, W * .15, BLACK_SUIT)
        s.blit(corner, (0, 0))
        s.blit(pygame.transform.rotate(corner, 180), (0, 0))

        def at(x, y):
            return W * (.5 + x), T * .47 + W * y
        side = (-.19, .17), (-.2, .05), (-.3, -.01), (-.21, -.12), (-.08, -.05), (0, .17)
        for points, tip, color in ((side, (-.3, -.01), horns[0]), ([(-x, y) for x, y in side], (.3, -.01), horns[2]),
                                   (((-.1, .17), (-.08, -.04), (0, -.25), (.08, -.04), (.1, .17)), (0, -.25), horns[1])):
            pygame.draw.polygon(s, color, [at(*p) for p in points])
            pygame.draw.circle(s, (222, 166, 58) if big else (150, 152, 160), at(*tip), W * .042)
        band = pygame.Rect(*at(-.19, .15), W * .38, W * .075)
        pygame.draw.rect(s, ink, band, border_radius=round(W * .03))
        self.write(s, "BIG" if big else "LITTLE", "bold", W * .1, W * .5, T * .47 + W * .33, ink)

    def paint(self, s, card, W, T):
        if card >= 52:
            self.joker(s, card == 53, W, T)
            return
        suit, r = R.suit(card), R.rank(card)
        color = RED_SUIT if suit in (1, 3) else BLACK_SUIT
        corner = pygame.Surface((W, T), pygame.SRCALPHA)
        self.write(corner, R.RANKS[r], "bold", W * .27, W * .145, W * .17, color, W * .22)
        draw_suit(corner, suit, W * .145, W * .39, W * .185, color)
        s.blit(corner, (0, 0))
        s.blit(pygame.transform.rotate(corner, 180), (0, 0))
        if r == 1:
            draw_suit(s, suit, W / 2, T / 2, W * .5, color)
        elif r > 10:
            box = pygame.Rect(W * .27, T * .13, W * .46, T * .74)
            pygame.draw.rect(s, (246, 236, 206), box, border_radius=round(W * .04))
            pygame.draw.rect(s, (200, 160, 84), box, max(1, round(W * .014)), border_radius=round(W * .04))
            self.write(s, R.RANKS[r], "display", W * .5, W / 2, T * .4, color, W * .36)
            draw_suit(s, suit, W / 2, T * .68, W * .24, color)
        else:
            for cx, cy in PIPS[r]:
                draw_suit(s, suit, W * (.33 + .17 * cx), T * (.17 + .11 * cy), W * .17, color)


class Sprite:
    """A card on its way to where it belongs."""
    def __init__(self, x, y, w):
        self.x, self.y, self.w, self.face, self.delay = x, y, w, 0.0, 0.0
        self.card = None                # what is on its face, when that is not the card itself
        self.goal = x, y, w, 0
        self.back = None                # the picture on its back; None until it is first placed

    def update(self, dt):
        if self.delay > 0:
            self.delay -= dt
            return
        x, y, w, face = self.goal
        k = 1 - math.exp(-dt * 11)
        self.x, self.y, self.w = self.x + (x - self.x) * k, self.y + (y - self.y) * k, self.w + (w - self.w) * k
        self.face += max(-dt * 5, min(dt * 5, face - self.face))

    def arrive(self):
        self.x, self.y, self.w, self.face = self.goal
        self.delay = 0

    @property
    def moving(self):
        return abs(self.x - self.goal[0]) + abs(self.y - self.goal[1]) > 6


# ---- before the game -------------------------------------------------------------------
def rules_of(cfg):
    """The settings as rules for a game online."""
    return RummyRules(cfg["target"], cfg["level"], cfg["sudden"])


def about(rules):
    """'to 500, hard computers, sudden death'"""
    return f"to {rules.target:,}, {rules.level} computers" + (", sudden death" if rules.sudden else "")


class RummyOptions:
    """What to play to, how well the computers play and the house rule, on the right page."""
    typed = None                        # the target while it is being typed

    def set_target(self, points):
        self.app.settings.rummy["target"] = max(50, min(100_000, points))

    def draw_options(self):
        ui, cfg = self.ui, self.app.settings.rummy
        ui.text("Play to", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        if self.typed is not None:
            self.typed = "".join(ch for ch in ui.typing(self.typed, 6) if ch.isdigit())
        hit = ui.field((680, 270, 150, 50), f"{cfg['target']}" if self.typed is None else self.typed, self.typed is not None)
        ui.text("points", 846, 294, "ui", 19)
        done = self.typed is not None and (ui.take((pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB)) or ui.click and not hit)
        if done:
            if self.typed:
                self.set_target(int(self.typed))
            self.typed = None
        elif hit:
            self.typed = ""
        for k, points in enumerate((100, 300, 500, 1000)):
            if ui.button((680 + 126 * k, 344, 116, 46), f"{points:,}", primary=cfg["target"] == points, size=18):
                self.set_target(points)
                self.typed = None
        ui.text("Whoever has the most points once someone gets there wins.", 680, 420, "ui", 17, PALE)
        ui.text("Computer players", 680, 470, "display", 26)
        ui.line(680, 496, 1180, 496, RULE, 2)
        for k, (level, about) in enumerate(LEVELS):
            if ui.button((680 + 169 * k, 512, 158, 46), ai.LEVELS[level].name, primary=cfg["level"] == level, size=18):
                cfg["level"] = level
            if cfg["level"] == level:
                ui.text(about, 680, 582, "ui", 17, PALE)
        ui.text("Sudden death", 680, 630, "display", 24)
        ui.text("House rule: a tie for the lead is settled by one card each.", 680, 660, "ui", 17, PALE)
        cfg["sudden"] = ui.toggle(1126, 632, cfg["sudden"])


class RummySetup(RummyOptions):
    KEY, TITLE = "rummy", "Rummy"           # KEY: which settings and records
    LINE = "Lay down runs, play off of everyone’s, and get rid of your last card."
    MOST, LEAST = R.MOST, 2                 # players
    ONLINE = True                           # whether it can be played online
    wire = art = None

    def __init__(self, app):
        self.app, self.ui, self.focus = app, app.ui, None

    @property
    def most(self):
        return self.MOST

    def role(self, i):
        return "you" if i == 0 else "computer"

    def update(self, dt):
        pass

    @property
    def cfg(self):
        return getattr(self.app.settings, self.KEY)

    @property
    def players(self):
        """The person, then the computers."""
        me = self.app.settings.me[0].strip() or "Player 1"
        return [me, *[n for n in NAMES if n.casefold() != me.casefold()][:self.cfg["computers"]]]

    def draw(self):
        ui, app, cfg = self.ui, self.app, self.cfg
        ui.screen.blit(app.backdrop("setup"), (0, 0))
        ui.text(self.TITLE, 58, 74, "display", 68)
        ui.text(self.LINE, 62, 128, "ui", 19, SOFT)
        ui.text("Players", 92, 212, "handb", 28, INK)
        players = self.players
        for i, name in enumerate(players):
            y = 268 + 58 * i
            ui.text(name, 92, y, "handb", 22, INK)
            if not (i == 0 and self.draw_mine(y)):
                ui.text(self.role(i), 470, y, "ui", 17, FADED, "midright")
            ui.line(92, y + 27, 568, y + 27, PAPER_LINE)
            if i == len(players) - 1 >= self.LEAST and ui.button((506, y - 20, 62, 40), "×", size=22, ink=True):
                cfg["computers"] = len(players) - 2
        if len(players) < self.most and ui.button((92, 632, 200, 46), "Add computer", size=18, ink=True):
            cfg["computers"] = len(players)
        self.draw_options()
        if ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            app.settings.save()
            app.go_home()
        elif self.ONLINE and ui.button((230, 722, 180, 50), app.online_label, size=18):
            app.settings.game = self.KEY
            app.settings.save()
            app.go_lobby()
        elif ui.button((422, 722, 130, 50), "Rules", size=18):
            app.overlay = "scoring"
        elif ui.button((564, 722, 130, 50), "Records", size=18):
            app.show_records()
        elif ui.button((982, 716, 240, 60), self.start_label, self.ready, True, 23, (pygame.K_RETURN, pygame.K_KP_ENTER)):
            app.settings.save()
            self.start(players)
        else:
            self.draw_more()

    start_label = "Start game"

    @property
    def ready(self):
        return self.typed is None

    def start(self, players):
        self.app.scene = self.table(players)
        self.app.introduce()

    def draw_mine(self, y):
        """What I play with, in my line of the list at y; False if there is nothing to choose."""
        if self.app.settings.hold:
            self.draw_back(532, y - 25, 36, (340, y - 21, 180, 42), 16)
        return bool(self.app.settings.hold)

    def draw_more(self):
        """More buttons, for a game that has them."""

    def table(self, players):
        cfg = self.cfg
        return RummyTable(self.app, players, cfg["target"], level=cfg["level"], sudden=cfg["sudden"])

    def draw_back(self, x, y, w, button, size):
        """The back of my cards at x, y, and a button to choose another."""
        cfg = self.app.settings
        if self.ui.button(button, f"Cards: {cfg.back_name}", size=size, ink=True):
            cfg.next_back()
        self.show_back(x, y, w, cfg.back)

    def show_back(self, x, y, w, back):
        self.art = self.art or Art(self.ui)
        self.ui.screen.blit(self.art.get(None, self.ui.px(w), back), self.ui.pt(x, y))

    def draw_help(self):
        draw_help(self.app)


def draw_help(app):
    ui, h = app.ui, 150 + 32 * len(HELP)
    y = (H - h) / 2
    ui.box((322, y, 636, h), PAPER, 10)
    ui.text("Rummy", 362, y + 44, "handb", 28, INK)
    for i, line in enumerate(HELP):
        ui.text(line, 362, y + 92 + 32 * i, "ui", 18, INK)
    if ui.button((750, y + h - 58, 168, 42), "Back", size=17, ink=True, key=(pygame.K_ESCAPE, pygame.K_RETURN)):
        app.overlay = None


# ---- the table ----------------------------------------------------------------------------
class CardTable(Playing):
    """What every table with cards has: the cards on their way, what is told, and the show around the game.
    game needs names and dealer; level is how well the computers play."""
    wire = None
    ME = 0                              # my seat; -1 if I only watch
    asked = 0.0                         # waiting this long for the server to confirm my move
    LAST = "Last round"                 # what can be seen again behind the podium
    stage = None                        # the podium, once it was needed

    def tell(self, text):
        self.news = [*self.news, text][-4:]

    def say(self, text, seconds=2.6):
        self.toast = [text, seconds]

    def notify(self, text, brief=False):
        self.say(text, .5 if brief else 3)

    def name(self, player):
        return "You" if player == self.ME else self.game.names[player]

    # -- online --
    def ask(self, move, **what):
        if self.wire.on and self.asked <= 0:
            self.asked = 3.0
            self.wire.play(move, **what)

    def refused(self):
        """The server did not allow what I asked for."""

    def listen(self):
        """Handle what has arrived from the server."""
        wire = self.wire
        wire.poll()
        try:
            while wire.stream:
                msg = wire.stream.popleft()
                kind = msg["t"]
                if kind == self.KEY:
                    if msg["g"] == wire.game_no:
                        self.follow(msg["ev"], msg["view"])
                    continue
                wire.take(msg)
                if kind == "start":
                    self.app.go_table(wire)
                    return
                if kind == "lobby":
                    self.app.go_lobby()
                    return
                if kind == "redo":
                    self.asked = 0
                    self.refused()
                elif kind not in ("owner", "watchers"):
                    self.someone_moved(kind, msg)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError):
            self.app.leave_network("Lost step with the server, so the game had to stop. You can go back to it.")
            return
        self.hear_room()

    # -- records --
    broken = 0                          # records set in this round

    def record(self, kind, value, player, detail):
        """Only people set records."""
        if player in self.people and self.app.records.offer(kind, value, self.game.names[player], detail):
            self.broken += 1

    # -- cards --
    @property
    def backs(self):
        """player -> the picture on the back of their cards. Whoever deals brings the deck, or else it
        is mine, and those without a picture of their own play with the cards of that deck."""
        backs = list(self.wire.holding) if self.wire else [""] * len(self.game.names)
        backs += [""] * (len(self.game.names) - len(backs))
        if self.ME >= 0:
            backs[self.ME] = backs[self.ME] or self.app.settings.back
        pack = backs[self.game.dealer] or self.app.settings.back or backs[self.ME]
        return [back or pack for back in backs]

    @staticmethod
    def face_of(card, sprite):
        """What to paint: a card, or None for the back."""
        return None if sprite.face <= .5 else card if card < 52 else sprite.card

    def paint_card(self, card, glow=None):
        s, ui = self.sprites[card], self.ui
        w = ui.px(s.w)
        img = self.art.get(self.face_of(card, s), w, s.back)
        x, y = ui.pt(s.x, s.y)
        if s.face not in (0, 1):                # turning over
            thin = max(2, round(img.get_width() * abs(2 * s.face - 1)))
            img = pygame.transform.smoothscale(img, (thin, img.get_height()))
            x += (w - thin) / 2
        if glow:
            ui.box((s.x - 3, s.y - 3, s.w + 6, s.w * TALL + 6), glow, 7)
        ui.screen.blit(img, (round(x), round(y)))

    # -- the show before and after the game (show.py) --
    details = False                     # the last round is shown instead of the podium

    @property
    def entries(self):
        backs = list(self.wire.holding) if self.wire else []
        backs += [""] * (len(self.game.names) - len(backs))
        if self.ME >= 0:
            backs[self.ME] = backs[self.ME] or self.app.settings.back
        note = f"{self.level.name.lower()} computer" if self.level else "computer"
        computers = [p[1] for p in self.wire.players] if self.wire else [i != self.ME for i in range(len(backs))]
        return [Entry(name, note if cpu else "", "cards", back, ()) for name, cpu, back in zip(self.game.names, computers, backs)]

    def draw_podium(self, dt):
        ui, show = self.ui, self.podium
        show.draw(dt, self.praise)
        if not show.done:
            if self.app.any_press():
                show.skip()
        elif ui.button((58, 724, 190, 54), self.leave_label, size=18):
            self.leave_result()
        elif ui.button((260, 724, 140, 54), self.LAST, size=18):
            self.details = True
        elif ui.button((412, 724, 130, 54), "Records", size=18):
            self.app.show_records()
        elif not self.decides:
            ui.text(f"Waiting for {self.wire.runner}…", 1222, 750, "ui", 20, SOFT, "midright")
        elif ui.button((982, 718, 240, 62), "Play again", primary=True, size=23, key=(pygame.K_RETURN, pygame.K_SPACE)):
            self.play_again()

    @property
    def praise(self):
        return f"{self.broken} new record{'s' if self.broken > 1 else ''} this round" if self.broken else ""


class RummyTable(CardTable):
    KEY = "rummy"
    KEYS = "Space draws, L lays down, D discards, R calls a rummy"
    DECK, MID, BIG = DECK, MID, BIG
    HELD = BACK, 15, 190                # cards in the hands of others: width, most apart, room for all
    HEAD, POT = 34, (58, 52, 47, 42, 38, 34, 30, 26, 22)        # above the cards in a pot, and how wide those may be
    lifted = None                       # where in the path I am about to pick up

    def __init__(self, app, names, target, rng=None, level="easy", sudden=False):
        self.app, self.ui, self.sounds = app, app.ui, app.sounds
        pygame.key.set_repeat()
        self.rng = rng or random.Random()
        self.game = R.Rummy(names, target, rng, sudden)
        self.level = ai.LEVELS[level]
        self.art = Art(self.ui)
        self.by_suit = True             # how my hand is sorted
        self.people, self.bots = [self.ME], len(names) > 1
        self.new_round()

    @classmethod
    def online(cls, app, wire):
        """The table of the room we are in, from what the server just said about it."""
        t = cls.__new__(cls)
        t.app, t.ui, t.sounds, t.wire, t.ME = app, app.ui, app.sounds, wire, wire.you
        pygame.key.set_repeat()
        t.rng, t.level, t.by_suit, t.art = random.Random(), ai.LEVELS[wire.rules.level], True, Art(t.ui)
        t.people = [i for i, p in enumerate(wire.players) if not p[1]]
        t.bots = len(t.people) < len(wire.players)
        if wire.watching:                       # those are not for my record book
            t.people = []
        t.game = Seen([p[0] for p in wire.players], wire.rules, None if wire.watching else wire.you)
        t.game.take_in(wire.view, fresh=True)
        t.new_round()
        if wire.step:                           # it was under way already
            t.turn_down(DOWN + 1)
            t.hold()
            t.place()
            for sprite in t.sprites.values():
                sprite.arrive()
            t.wait, t.news = 0, []
            if t.game.duel and t.game.champion is None:
                t.mode, t.duel, t.thinking = "sudden", t.game.duel, {}
                t.turned = 1 if t.duel.done else -.7
            elif t.game.phase == R.OVER:
                t.mode = "over"
                t.score()
        return t

    def new_round(self):
        self.mode = "play"              # "over" while the result of a round is shown, "sudden" in sudden death
        self.selected = []
        self.done = {}                  # card of a finished run -> seconds since that was so
        self.choice = []                # where the selected cards could go, while asking
        self.news = []                  # what happened, newest last
        self.broken = 0
        self.toast = None
        self.callers = []               # [seconds left, computer] about to call a rummy
        game = self.game
        self.sprites = {c: Sprite(*self.DECK, self.MID) for c in (*range(52), *game.deck, *(c for h in game.hands for c in h))}
        if any(len(h) != R.HAND for h in game.hands) or not game.path:     # not at its beginning
            self.wait = 0
            return
        order = [game.hands[(game.dealer + 1 + k) % len(game.names)][i]
                 for i in range(R.HAND) for k in range(len(game.names))]
        for k, card in enumerate([*order, game.path[0]]):
            self.sprites[card].delay = .3 + .06 * k
        self.wait = .3 + .06 * len(order) + .7
        self.tell(f"{game.names[game.dealer]} deals.")

    # -- little helpers --
    @property
    def mine(self):
        """It is my turn and I may do something."""
        return (self.game.current == self.ME and self.game.phase != R.OVER and self.wait <= 0
                and (not self.wire or self.wire.on and self.asked <= 0))

    def turn_down(self, dt):
        """Only runs that can still be played on stay face up."""
        for run in self.game.runs:
            if self.game.finished(run):
                for card in run.cards:
                    self.done[card] = self.done.get(card, 0) + dt

    def hold(self):
        """The card I picked the path up for has to be played first, so it is always selected."""
        must = self.game.must
        if must is not None and self.game.current == self.ME and must not in self.selected:
            self.selected = [must, *self.selected]

    def tap(self, card):
        """Select a card in my hand, or put it back."""
        self.sounds.play("pick")
        self.choice = []
        if card not in self.selected:
            self.selected = [*self.selected, card]
        elif card == self.game.must and self.game.current == self.ME:
            self.say(f"The {label(card)} has to be in this run.")
        else:
            self.selected = [c for c in self.selected if c != card]

    # -- moves, by anyone --
    # Each does something in the game and then tells about it. Online the server does the
    # first and tells every device, which then only does the second.
    def after(self, player, seconds=.9):
        """Something was done: check how things stand now."""
        game = self.game
        self.selected = [c for c in self.selected if c in game.hands[self.ME]]
        self.choice = []
        self.hold()
        self.wait = seconds if game.current != self.ME else 0 if player == self.ME else .25
        if game.phase == R.OVER:
            self.wait = 1.6
            self.tell("The deck is empty and nobody can play." if game.out is None else
                      f"{self.name(game.out)} {'go' if game.out == self.ME else 'goes'} out!")
        elif game.current != player and not game.hands[player]:
            self.tell(f"{self.name(player)} {'are' if player == self.ME else 'is'} floating.")

    def report(self, do, who, cards=(), empty=False, new=False, killed=False):
        """Show and tell what someone did."""
        name, me = self.name(who), who == self.ME
        more = f" and {len(cards) - 1} more." if len(cards) > 1 else "."
        if do == "call":
            self.callers = []
            self.sounds.play("hot")
            self.say(f"Rummy on the board! {name} {'get' if me else 'gets'} the {label(cards[0])}.", 3.2)
            self.tell(f"{name} called the {label(cards[0])}.")
            self.wait = max(self.wait, 1.0)
            self.selected = [c for c in self.selected if c in self.game.hands[self.ME]]
            if self.game.phase == R.OVER:
                self.wait = 1.6
            return
        if do == "draw":
            self.sounds.play("pick")
            self.tell(f"{name} {'play on' if me else 'plays on'} without drawing." if empty else f"{name} drew from the deck.")
        elif do == "take":
            self.callers = []
            if len(cards) > 1:
                self.record("r_take", len(cards), who, f"from the {label(cards[0])} on")
            self.sounds.play("pick")
            self.tell(f"{name} took the {label(cards[0])}{more}")
        elif do == "lay":
            self.sounds.clack(.8)
            self.tell(f"{name} killed the {kind_of(cards[0])}." if killed else f"{name} laid down {len(cards)} cards." if new
                      else f"{name} played the {label(cards[0])}{more}")
        else:
            self.sounds.clack(.5)
            self.tell(f"{name} discarded the {label(cards[0])}.")
        # After a discard, time to notice a rummy
        self.after(who, {"draw": 1.2, "take": 1.2, "lay": 1.1, "discard": 1.5}[do])

    def draw_card(self):
        if self.wire:
            return self.ask("draw")
        who, empty = self.game.current, not self.game.deck
        self.game.draw()
        self.report("draw", who, empty=empty)

    def take(self, i):
        if self.wire:
            return self.ask("take", card=self.game.path[i])
        who, cards = self.game.current, self.game.take(i)
        if cards:
            self.report("take", who, cards)

    def lay(self, cards, target):
        if self.wire:
            return self.ask("lay", cards=list(cards), to=target)
        game, who = self.game, self.game.current
        killed = target is not None and game.runs[target].kind == "set"
        if game.lay(cards, target):
            self.report("lay", who, cards, new=target is None, killed=killed)

    def discard(self, card):
        if self.wire:
            return self.ask("discard", card=card)
        game, who = self.game, self.game.current
        if game.discard(card):
            self.callers = [[self.rng.uniform(*self.level.calls), k] for k in range(1, len(game.names))
                            if game.can_call(k) and self.rng.random() < self.level.notice]
            self.report("discard", who, [card])

    def call(self, player):
        """Rummy on the board!"""
        game = self.game
        if game.phase == R.OVER:
            return
        if not game.can_call(player):
            if player == self.ME:
                self.say("That card does not play on the table." if game.rummy_by != self.ME else "You discarded that one yourself.")
        elif self.wire:
            self.wire.play("call", card=game.path[-1])
        else:
            self.report("call", player, [game.call(player)])

    # -- online --
    def follow(self, event, view):
        """Someone did something. The view says how things stand after it."""
        do, who, game = event["do"], event["who"], self.game
        fresh = do == "next"
        was = game.take_in(view, who if type(who) is int else None, fresh)
        if who == self.ME or do not in ("call", "pick"):
            self.asked = 0
        if fresh:
            self.new_round()
            return
        for card, before in was.items():
            old, sprite = self.sprites.get(before) or Sprite(*self.DECK, self.MID), Sprite(0, 0, 0)
            sprite.x, sprite.y, sprite.w, sprite.face = old.x, old.y, old.w, old.face
            sprite.card, sprite.back = before if before < 52 else None, old.back
            self.sprites[card] = sprite
        for card in (*game.deck, *(c for h in game.hands for c in h)):
            self.sprites.setdefault(card, Sprite(*self.DECK, self.MID))
        if do in ("sudden", "again", "pick", "won"):
            if do == "won":
                self.mode = "over"
                self.score_win()
                return
            self.duel = game.duel
            if do != "pick":
                self.mode = "sudden"
                self.new_cards()
                self.thinking = {}
            else:
                self.sounds.clack(.5)
            return
        cards = event["cards"] if do in ("take", "lay") else [event["card"]] if do in ("discard", "call") else []
        self.report(do, who, cards, event.get("empty") is True, event.get("new") is True, event.get("killed") is True)

    # -- records --
    def score(self):
        """A round is over: what goes into the record book."""
        game = self.game
        if not game.rounds:
            return
        for p, (pot, left, points) in enumerate(game.rounds[-1]):
            if points > 0:
                self.record("r_round", points, p, f"{pot} laid down, {left} left" if left else f"{pot} laid down")
            if left:
                self.record("r_left", left, p, f"round {len(game.rounds)}")
        self.score_win()

    def score_win(self):
        game = self.game
        if not game.winners:
            return
        p = game.winners[0]
        total = game.totals[p]
        second = max(t for k, t in enumerate(game.totals) if k != p)
        rest, goal = f"{total:,} to {second:,}", f"playing to {game.target:,}"
        self.record("r_win", total, p, goal)
        if total > second:
            self.record("r_margin", total - second, p, rest)
        self.record("r_close", total - second, p, rest + (", sudden death" if game.champion is not None else ""))
        self.record("r_quick", len(game.rounds), p, goal)
        if self.bots and p == self.ME and not self.wire:
            self.app.beat("rummy", self.level.name.lower())
        if self.bots and p == self.ME:
            self.record("r_level", list(ai.LEVELS.values()).index(self.level) + 1, p, rest)

    def think(self):
        """The next step of a computer player."""
        game = self.game
        if game.phase == R.DRAW:
            at = ai.choose_draw(game, self.level)
            self.draw_card() if at is None else self.take(at)
        elif play := ai.choose_play(game, self.rng, self.level):
            self.lay(*play)
        else:
            self.discard(ai.choose_discard(game, self.level))

    def update(self, dt):
        if self.wire:
            self.asked = max(0, self.asked - dt)
            self.listen()
            if self.app.scene is not self:
                return
        for s in self.sprites.values():
            s.update(dt)
        self.turn_down(dt)
        if self.toast:
            self.toast[1] -= dt
            if self.toast[1] <= 0:
                self.toast = None
        if self.mode == "sudden":
            self.update_sudden(dt)
        if self.mode != "play":
            return
        self.wait -= dt
        for caller in self.callers:
            caller[0] -= dt
            if caller[0] <= 0:
                self.call(caller[1])
                break
        if self.wait > 0:
            return
        if self.game.phase == R.OVER:
            self.mode = "over"
            self.score()
            if not self.game.winners:           # the podium has sounds of its own
                self.sounds.play("bank")
        elif self.game.current != self.ME and not self.wire:
            self.think()

    # -- where everything goes --
    def sorted_hand(self):
        if self.ME < 0:
            return []
        def by(card):
            return (R.suit(card), R.rank(card)) if self.by_suit else (R.rank(card), R.suit(card))
        return sorted(self.game.hands[self.ME], key=by)

    def emote_at(self, p):
        x, y, w, h = self.regions()[p]
        return x + w / 2, y + h / 2

    def regions(self):
        """player -> their part of the felt. Mine is the last, next to my hand."""
        n = len(self.game.names)
        across = 1 if n <= 3 else 2
        rows = -(-n // across)
        w, h = (FELT[2] - 12) / across, 440 / rows
        order = [(self.ME + k) % n for k in range(1, n + 1)]
        return {p: (FELT[0] + 6 + w * (i % across) + 3, FELT[1] + 4 + h * (i // across) + 3, w - 6, h - 6)
                for i, p in enumerate(order)}

    def pot_layout(self, player, r):
        """[(card, x, y, w)] for what a player has laid down: as large as fits."""
        groups = [[c for c in run.cards if run.owner[c] == player] for run in self.game.runs]
        groups = [g for g in groups if g]
        x0, y0, wide, high = r[0] + 12, r[1] + self.HEAD, r[2] - 24, r[3] - self.HEAD - 6
        for w in self.POT:
            step, gap = w * .42, w * .3
            x, y, spots = x0, y0, []
            for g in groups:
                need = w + step * (len(g) - 1)
                if x > x0 and x + need > x0 + wide:
                    x, y = x0, y + w * TALL * .78
                for c in g:
                    spots.append((c, x, y, w))
                    x += step
                x += w - step + gap
            if y + w * TALL <= y0 + high:
                break
        return spots

    def path_step(self):
        n = len(self.game.path)
        return min(30, (PATH[2] - MID) / max(1, n - 1))

    def path_spots(self):
        """[(place in the path, x, y)]"""
        step = self.path_step()
        return [(i, PATH[0] + step * i, PATH[1]) for i in range(len(self.game.path))]

    def hand_spots(self):
        cards = self.sorted_hand()
        step = min(BIG + 6, (HAND[2] - BIG) / max(1, len(cards) - 1))
        x0 = HAND[0] + (HAND[2] - BIG - step * (len(cards) - 1)) / 2
        return [(c, x0 + step * i, HAND[1] - (14 if c in self.selected else 0)) for i, c in enumerate(cards)]

    def place(self):
        """Give every card its goal. Returns them in the order they are painted."""
        game, order, backs = self.game, [], self.backs
        pack = backs[game.dealer]

        def put(card, x, y, w, face, back=pack):
            s = self.sprites[card]
            s.goal = x, y, w, face
            if s.back is None:                          # it comes from the deck
                s.back = pack
            if s.face > .5 or not s.moving:             # never while its back is seen on the way
                s.back = back
            order.append(card)
        for card in game.deck:
            put(card, *self.DECK, self.MID, 0)
        for p, r in self.regions().items():
            for spot in self.pot_layout(p, r):
                put(*spot, int(self.done.get(spot[0], 0) < DOWN), backs[p])
            if p != self.ME:
                hand, (w, most, room) = sorted(game.hands[p]), self.HELD
                step = min(most, room / max(1, len(hand)))
                for i, card in enumerate(hand):
                    put(card, r[0] + r[2] - 14 - w - step * (len(hand) - 1 - i), r[1] - 1, w, int(game.phase == R.OVER), backs[p])
        for i, x, y in self.path_spots():
            put(game.path[i], x, y - (12 if self.lifted is not None and i >= self.lifted else 0), self.MID, 1)
        for card, x, y in self.hand_spots():
            put(card, x, y, self.BIG, 1)
        return order

    def under_mouse(self, spots, w):
        """The topmost of [(thing, x, y)] under the mouse."""
        for thing, x, y in reversed(spots):
            if self.ui.over((x, y, w, w * TALL)):
                return thing
        return None

    # -- painting --
    def backdrop(self):
        app = self.app
        if "rummy" not in app._backdrops:
            ui, real = self.ui, self.ui.screen
            page = app.wood_page()
            ui.screen = page
            app.tray(TRAY, FELT)
            app.paper(PAD)
            ui.screen = real
            app._backdrops["rummy"] = page
        return app._backdrops["rummy"]

    def standing(self, p):
        """What to say next to a name."""
        game = self.game
        text = f"pot {game.pot(p)}" + ("" if game.hands[p] or game.phase == R.OVER else ", floating")
        if self.wire and p != self.ME:
            _, cpu, _, _, here = self.wire.players[p]
            text += ", away" if not here and not cpu else ", computer" if cpu and not self.name(p).startswith("Computer") else ""
        return text

    def draw(self):
        ui, game = self.ui, self.game
        ui.screen.blit(self.backdrop(), (0, 0))
        at = self.under_mouse(self.path_spots(), MID)
        drawing = self.mine and game.phase == R.DRAW
        self.lifted = at if drawing and at is not None and game.can_take(at) else None

        for p, r in self.regions().items():
            now = p == game.current and game.phase != R.OVER
            ui.box(r, FELT_DARK, 10, BRASS if now else (12, 46, 45), 2, 190)
            ui.text(self.name(p), r[0] + 12, r[1] + 17, "bold", 17, BRASS if now else CREAM)
            ui.text(self.standing(p), r[0] + 18 + ui.width(self.name(p), "bold", 17), r[1] + 18, "ui", 15, PALE)
        ui.box((DECK[0] - 3, DECK[1] - 3, MID + 6, MID * TALL + 6), (19, 66, 63), 8)
        ui.box((PATH[0] - 3, PATH[1] - 3, MID + 6, MID * TALL + 6), (19, 66, 63), 8)

        where, over = self.draw_cards()
        x, y = DECK[0] + MID / 2, DECK[1] + MID * TALL / 2
        ui.box((x - 17, y - 13, 34, 26), FELT_DARK, 13)
        ui.text(f"{len(game.deck)}", x, y - 1, "bold", 15, CREAM, "center")

        self.draw_pad()
        self.draw_controls(where, at, over)

    def draw_cards(self):
        """All cards. Returns where the selected ones could go, and the card on the table under the mouse."""
        ui, game = self.ui, self.game
        order = self.place()
        where = game.targets(self.selected) if self.mine else []
        glows = {c: BRASS for t in where if t is not None for c in game.runs[t].cards}
        if self.mine and game.must is not None:
            glows[game.must] = BRASS
        seen = [(c, self.sprites[c].x, self.sprites[c].y, self.sprites[c].w) for run in game.runs for c in run.cards]
        over = next((c for c, x, y, w in reversed(seen) if ui.over((x, y, w, w * TALL))), None)
        if over is not None and over not in glows:
            glows.update({c: PALE for c in next(run for run in game.runs if over in run.cards).cards})
        deck, rest = set(game.deck[:-2]), []
        for card in order:
            if card in deck and not self.sprites[card].moving:
                continue
            (rest if self.sprites[card].moving else [None]).append(card)
            if not self.sprites[card].moving:
                self.paint_card(card, glows.get(card))
        for card in rest:                       # on top of everything else
            self.paint_card(card)
        return where, over

    def draw_pad(self):
        ui, game = self.ui, self.game
        x, y, w, h = PAD
        ui.text("Rummy", x + 18, y + 38, "handb", 25, INK)
        ui.text(f"to {game.target:,}", x + w - 18, y + 41, "hand", 16, FADED, "midright")
        n = len(game.names)
        for i, name in enumerate(game.names):
            cy = y + 78 + 31 * i
            ui.text(self.name(i), x + 18, cy, "handb" if i == self.ME else "hand", 18, INK)
            if i == game.dealer:
                ui.text("dealer", x + 178, cy + 2, "ui", 13, FADED, "midright")
            ui.text(f"{game.totals[i]:,}", x + w - 18, cy, "handb", 19, RED if game.totals[i] < 0 else INK, "midright")
            ui.line(x + 18, cy + 16, x + w - 18, cy + 16, PAPER_LINE)
        top, col = y + 78 + 31 * n + 6, (w - 30) / n
        ui.text("Rounds", x + 18, top + 4, "ui", 14, FADED)
        rows = int((y + h - top - 24) // 23)
        for k, scores in enumerate(game.rounds[-rows:]):
            for i, (_, _, score) in enumerate(scores):
                ui.text(f"{score:+d}", x + 15 + col * (i + 1) - 4, top + 28 + 23 * k, "hand", 15 if n > 4 else 16,
                        RED if score < 0 else INK, "midright")

    def hint(self):
        """What I could do now."""
        game = self.game
        if game.phase == R.OVER:
            return ""
        if game.current != self.ME:
            away = self.wire and not self.wire.players[game.current][4] and not self.wire.players[game.current][1]
            return f"{game.names[game.current]} is away…" if away else f"{game.names[game.current]} is playing…"
        if game.phase == R.DRAW and not game.deck:
            return "The deck is empty: pick up a card that plays, or click the deck to go on without."
        if game.phase == R.DRAW:
            return ("You are floating: draw a card from the deck." if game.floating
                    else "Your turn: draw from the deck, or pick up from the path.")
        if game.must is not None:
            return f"Add the cards that go with the {label(game.must)}, then lay them down." if len(self.selected) < 2 and not (
                game.targets(self.selected)) else f"Make a run with the {label(game.must)} first."
        if game.floating and game.fits(game.hand[0]):
            return "It plays: put it on the table."
        if not any(map(game.can_discard, game.hand)):
            return "You cannot discard the card you just picked up, so play it."
        if len(self.selected) == 1 and self.selected[0] in game.taken and not game.fits(self.selected[0]):
            return f"You just picked up the {label(self.selected[0])}, so discard another card."
        if self.selected and game.strands(self.selected):
            return "That leaves only the card you just picked up, and you cannot discard that."
        return "Lay down what you like, then discard one card."

    def draw_controls(self, where, at, over):
        ui, game = self.ui, self.game
        if self.toast:
            text = ui.fit(self.toast[0], "bold", 20, 760)
            w = ui.width(text, "bold", 20) + 50
            ui.box((492 - w / 2, 222, w, 46), BRASS, 23, (122, 84, 34), 2)
            ui.text(text, 492, 244, "bold", 20, DARK, "center")
        ui.text(self.hint(), 32, 634, "bold", 18, BRASS if self.mine else SOFT)
        left = game.hands[self.ME]
        if left and self.ME >= 0:
            ui.text(f"{sum(map(R.value, left))} in your hand", 948, 634, "ui", 16, SOFT, "midright")
        for i, line in enumerate(self.news):
            ui.text(ui.fit(line, "ui", 15, 282), 982, 634 + 24 * i, "ui", 15, SOFT, alpha=110 + 145 * (i + 1) // len(self.news))

        if self.choice:
            ui.text("Where should they go?", 1121, 516, "bold", 17, CREAM, "center")
            for k, target in enumerate(self.choice[:4]):
                r = (980 + 145 * (k % 2), 534 + 46 * (k // 2), 137, 40)
                if ui.button(r, self.place_name(target), size=15, primary=True):
                    self.lay(self.selected, target)
                    return
        else:
            one = self.selected[0] if len(self.selected) == 1 else None
            if ui.button((980, 502, 282, 50), "Lay down", bool(where), True, 20, (pygame.K_l, pygame.K_RETURN, pygame.K_KP_ENTER)):
                if len(where) == 1:
                    self.lay(self.selected, where[0])
                else:
                    self.choice = where
                return
            if ui.button((980, 562, 137, 48), "Discard", self.mine and one is not None and game.can_discard(one), size=18, key=(pygame.K_d,)):
                self.discard(one)
                return
            if ui.button((1125, 562, 137, 48), "Rummy!", bool(game.path) and game.phase != R.OVER and self.ME >= 0, size=18, key=(pygame.K_r,)):
                self.call(self.ME)
                return
        keys = [("By rank" if self.by_suit else "By suit", "sort"), ("Rules", "scoring"), ("Menu", "menu")]
        if self.app.talks:
            keys.insert(2, (self.app.chat_label, "chat"))
        wide = (288 - self.app.emoji_room) / len(keys)
        for k, (name, what) in enumerate(keys):
            if ui.button((980 + wide * k, 742, wide - 6, 42), name, primary=what == "chat" and bool(self.app.line.news),
                         size=16 if len(keys) == 3 else 14):
                self.kick = None
                if what == "sort":
                    self.by_suit = not self.by_suit
                else:
                    self.app.overlay = what
                return
        self.touch_cards(where, at, over)

    @staticmethod
    def card_range(run):
        return f"{R.RANKS[R.rank(run.cards[0])]}–{R.RANKS[R.rank(run.cards[-1])]} {SUIT_NAMES[R.suit(run.cards[0])]}"

    def place_name(self, target):
        if target is None:
            return "A new run"
        run = self.game.runs[target]
        return f"Kill the {kind_of(run.cards[0])}" if run.kind == "set" else f"On {self.card_range(run)}"

    def touch_cards(self, where, at, over):
        """Clicks on the cards themselves."""
        ui, game = self.ui, self.game
        if game.phase == R.OVER or self.ME < 0:
            return
        card = self.under_mouse([(c, x, y) for c, x, y in self.hand_spots()], BIG)
        if card is not None:
            if ui.clicked((0, 0, 1280, 800)):
                self.tap(card)
            return
        drawing = self.mine and game.phase == R.DRAW
        if drawing and (ui.clicked((*DECK, MID, MID * TALL)) or ui.take((pygame.K_SPACE,))):
            self.draw_card()
        elif at is not None and ui.clicked((PATH[0], PATH[1] - 14, PATH[2], MID * TALL + 14)):
            top = at == len(game.path) - 1
            if drawing and game.can_take(at):
                self.take(at)
            elif drawing and game.floating:
                self.say("You are floating, so you draw from the deck.")
            elif drawing:
                self.say(f"You need a run with the {label(game.path[at])} to pick up from there.")
            elif top:
                self.call(self.ME)
        elif over is not None and ui.click:
            target = next((t for t in where if t is not None and over in game.runs[t].cards), None)
            if target is not None:
                ui.click = None
                self.lay(self.selected, target)

    # -- after a round --
    # Sudden death: everyone who is tied picks one of three cards.
    def start_sudden(self):
        if self.wire:
            self.ask("sudden")
            return
        self.mode, self.duel = "sudden", R.SuddenDeath(self.game.tied, self.game.rng)
        self.new_cards()

    def new_cards(self):
        self.sounds.play("pick")
        self.thinking = {p: self.rng.uniform(1.2, 3.2) for p in self.duel.players if p != self.ME}
        self.turned = -.7               # below 0: a moment's rest once all have picked; 1: the cards are turned over

    def pick(self, i):
        if self.wire:
            self.ask("pick", i=i)
        elif self.duel.pick(self.ME, i):
            self.sounds.clack(.5)

    def update_sudden(self, dt):
        duel = self.duel
        for p in self.thinking:
            self.thinking[p] -= dt
            if self.thinking[p] <= 0 and duel.pick(p, self.rng.randrange(3)):
                self.sounds.clack(.4)
        if duel.done and self.turned < 1:
            self.turned = min(1, self.turned + dt * 2.5)
            if self.turned == 1:
                self.sounds.play("win" if duel.best == [self.ME] else "bank")

    def sudden_layout(self):
        """(panel, {player: (x, y) of their first card})"""
        players = sorted(self.duel.players, key=lambda p: p != self.ME)
        across = 1 if len(players) <= 3 else 2
        rows = -(-len(players) // across)
        w, h = 90 + 440 * across, 206 + 136 * rows
        x, y = (1280 - w) / 2, (H - h) / 2
        return (x, y, w, h), {p: (x + 190 + 440 * (i % across), y + 116 + 136 * (i // across)) for i, p in enumerate(players)}

    def draw_sudden(self):
        ui, duel = self.ui, self.duel
        ui.shade(120)
        (x, y, w, h), spots = self.sudden_layout()
        ui.box((x, y, w, h), PAPER, 12)
        ui.text("Sudden death", 640, y + 44, "display", 38, INK, "center")
        over, best = self.turned == 1, duel.best if self.turned == 1 else []
        mine = self.ME in duel.players and self.ME not in duel.picks
        ui.text((f"{self.name(best[0])} {'win' if best[0] == self.ME else 'wins'} the game!" if len(best) == 1 else
                 "A tie again! Whoever shares the highest card plays on.") if over else
                "Pick one of your three cards. The highest wins." if mine else "The highest card wins, aces high.",
                640, y + 86, "bold", 18, RED if over else INK, "center")
        for p, (cx, cy) in spots.items():
            ui.text(ui.fit(self.name(p), "handb", 21, 140), cx - 160, cy + 50, "handb", 21, INK)
            if over and len(best) < len(duel.players):
                ui.text("highest" if p in best else "out", cx - 160, cy + 78, "ui", 16, RED if p in best else FADED)
            for i, card in enumerate(duel.cards[p]):
                r = (cx + 92 * i, cy, 80, 80 * TALL)
                picked = duel.picks.get(p) == i
                choose = p == self.ME and mine
                if picked or choose and ui.over(r):
                    ui.box((r[0] - 4, r[1] - 4, r[2] + 8, r[3] + 8), BRASS, 8)
                face = max(0, self.turned) if picked else 0
                img = self.art.get(card if face > .5 else None, ui.px(80), self.backs[p])
                px, py = ui.pt(r[0], r[1])
                if 0 < face < 1:
                    thin = max(2, round(img.get_width() * abs(2 * face - 1)))
                    px += (img.get_width() - thin) / 2
                    img = pygame.transform.smoothscale(img, (thin, img.get_height()))
                if p in duel.picks and not picked:
                    img = img.copy()
                    img.set_alpha(110)
                ui.screen.blit(img, (round(px), round(py)))
                if choose and (ui.clicked(r) or ui.take((pygame.K_1 + i,))):
                    self.pick(i)
                    mine = False
        if over and self.wire:
            ui.text("The next cards come in a moment." if len(best) > 1 else "", 640, y + h - 46, "ui", 17, FADED, "center")
        elif over and ui.button((x + w - 230, y + h - 72, 200, 52), "Go on" if len(best) == 1 else "Three more cards", primary=True,
                              key=(pygame.K_RETURN, pygame.K_SPACE)):
            self.sudden_next(best)

    def sudden_next(self, best):
        if len(best) == 1:
            self.game.champion, self.mode = best[0], "over"
            self.score_win()
        else:
            self.duel.again()
            self.new_cards()

    # -- the show before and after the game (show.py) --
    def versus(self):
        computers = f" · {self.level.name.lower()} computers" if self.bots else ""
        return Versus(self.app, self.entries, "Rummy", f"First to {self.game.target:,}{computers}", "Shuffle up and deal!")

    @property
    def podium(self):
        """Once somebody has won, unless the last round is to be seen."""
        game = self.game
        if self.mode != "over" or not game.winners or self.details:
            return None
        if self.stage is None:
            won = game.winners[0]
            self.stage = Podium(self.app, ranked([e._replace(name=self.name(i), score=f"{game.totals[i]:,}") for i, e in enumerate(self.entries)],
                                                 [(i == won, total) for i, total in enumerate(game.totals)]),
                                "You win!" if won == self.ME else f"{game.names[won]} wins!", not self.app.SHOW)
        return self.stage

    def draw_result(self, dt):
        if self.mode == "sudden":
            self.draw_sudden()
            return
        if self.podium:
            self.draw_podium(dt)
            return
        ui, game = self.ui, self.game
        ui.shade(120)
        n, winners = len(game.names), game.winners
        h = 236 + 44 * n
        x, y = 330, (H - h) / 2
        ui.box((x, y, 620, h), PAPER, 12)
        title = (("You win!" if winners[0] == self.ME else f"{game.names[winners[0]]} wins!") if winners
                 else f"Round {len(game.rounds)}")
        ui.text(title, 640, y + 52, "display", 40, INK, "center")
        for text, right in (("pot", 640), ("hand", 720), ("round", 812), ("total", 912)):
            ui.text(text, right, y + 100, "ui", 16, FADED, "midright")
        for i, k in enumerate(sorted(range(n), key=lambda k: (-game.totals[k], k not in winners))):
            pot, left, score = game.rounds[-1][k]
            cy, font = y + 134 + 44 * i, "handb" if k in winners else "hand"
            if k in winners:
                ui.box((x + 24, cy - 20, 572, 42), (250, 218, 140), 8)
            ui.text(self.name(k) + (" (out)" if k == game.out else ""), x + 40, cy, font, 21, INK)
            for text, right, color in ((f"{pot}", 640, INK), (f"−{left}" if left else "0", 720, RED if left else INK),
                                       (f"{score:+d}", 812, RED if score < 0 else INK), (f"{game.totals[k]:,}", 912, INK)):
                ui.text(text, right, cy, font, 21, color, "midright")
        if game.champion is not None:
            ui.text(f"{self.name(game.champion)} won the tie in sudden death.", 640, y + h - 98, "bold", 17, RED, "center")
        elif game.tied:
            ui.text(f"A tie for the lead: {'sudden death' if game.sudden else 'another round'} decides.", 640, y + h - 92, "bold", 17, RED, "center")
        elif self.broken:
            ui.text(self.praise, 640, y + h - 95, "handb", 18, RED, "center")
        left, right, enter = (x + 30, y + h - 76, 180, 54), (x + 390, y + h - 76, 200, 54), (pygame.K_RETURN, pygame.K_SPACE)
        what, act = self.next_step()
        if ui.button(left, self.leave_label, ink=True, size=18):
            self.leave_result()
        elif not self.decides:
            ui.text(f"Waiting for {self.wire.runner}…", x + 590, y + h - 48, "bold", 18, FADED, "midright")
        elif ui.button(right, what, primary=True, key=enter):
            act()

    def next_step(self):
        """(label, what it does) of the button under the result of a round."""
        game = self.game
        if game.winners:
            return "Play again", self.play_again
        if game.tied and game.sudden:
            return "Sudden death", self.start_sudden
        return "Next round", self.deal_again

    def deal_again(self):
        if self.wire:
            self.ask("next")
        else:
            self.game.deal()
            self.new_round()

    def play_again(self):
        if self.wire:
            self.wire.say(t="start")            # the answer brings everyone to a new table
        else:
            self.app.scene = type(self)(self.app, self.game.names, self.game.target, level=self.level.name.lower(),
                                        sudden=self.game.sudden)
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
            self.app.go_rummy()
