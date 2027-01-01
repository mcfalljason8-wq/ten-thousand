"""Texas Hold 'Em on the PC: choosing who plays, the table, chips and betting."""
import random
from dataclasses import replace

import pygame

from . import holdem as H
from . import holdem_ai as ai
from .holdem_match import BUYS, STAKES, HoldemRules, Seen, about, number
from .purses import PRIZES
from .rummy_table import PALE, RULE, TALL, Art, CardTable, RummySetup, Sprite
from .show import Entry, Podium, Versus, place_name, ranked
from .ui import BRASS, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, PAPER_LINE, RED, SOFT

RED_HOT = (240, 120, 100)
RAIL, PAD = (22, 40, 941, 556), (980, 18, 282, 706)
CHIP_COLORS = ((5000, (34, 156, 164)), (1000, (214, 158, 46)), (500, (138, 74, 194)), (100, (40, 40, 48)),
               (25, (44, 150, 88)), (5, (190, 44, 40)), (1, (232, 226, 210)))
LEVELS = (("easy", "Calls a lot, and believes everyone."),
          ("medium", "Knows its odds, and folds bad cards."),
          ("hard", "Reads your bets, and bluffs now and then."))
HANDS = (("Royal flush", "10, J, Q, K, A of one suit"),
         ("Straight flush", "five in sequence in one suit: 10 9 8 7 6 of hearts"),
         ("Four of a kind", "four aces, or four 3s"),
         ("Full house", "three of one rank and two of another: 8 8 8 4 4"),
         ("Flush", "five of one suit, not in sequence: Q 10 7 6 2 of clubs"),
         ("Straight", "five in sequence, not all of one suit: 9 8 7 6 5"),
         ("Three of a kind", "three of one rank: J J J 7 4"),
         ("Two pairs", "Q Q 7 7 4"),
         ("One pair", "10 10 K 4 3"),
         ("No pair", "the highest cards decide: an ace beats a king"))
HELP_TEXT = ("Everyone gets two cards face down. Five more come face up in the middle, for everyone: three (the flop), "
             "one (the turn) and one (the river), with a card burned before each.",
             "Before the cards, and after each of those steps, there is a round of betting: fold, check, call or raise.",
             "The two players left of the button put in the blinds. The button moves on by one seat after every hand. "
             "With two players left, the button has the small blind.",
             "A raise adds at least as much as the last one. All your chips are always enough to stay in, for the part of the pot you can match.",
             "The best five of your two cards and the five in the middle win. Equal hands share the pot. "
             "If everyone else folds, the pot is yours without showing.",
             "Casual: whoever has no chips left is out, and the last one with chips wins. "
             "Pro: you buy in from your purse, and may leave with your chips at any time.")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def month_name(month, year=False):
    """'2026-12' as people say it."""
    try:
        name = MONTHS[int(month[5:7]) - 1]
    except (ValueError, IndexError):
        return month
    return f"{name} {month[:4]}" if year else name


def rules_of(cfg):
    """The settings as rules for a game online."""
    if cfg["tier"] != "pro":
        return HoldemRules(False, cfg["chips"], cfg["rise"], cfg["ante"], cfg["level"])
    return HoldemRules(True, cfg["buy"], 0, False, cfg["level"], cfg["small"], cfg["big"], cfg["stake"], cfg["limit"])


def fit_stakes(cfg):
    """The blinds have to go with the buy-in, and with each other."""
    cfg["big"] = max(2, min(cfg["big"], cfg["buy"] // 5))
    cfg["small"] = max(1, min(cfg["small"], cfg["big"]))
    cfg["stake"] = max(0, min(cfg["stake"], cfg["big"]))


def draw_chips(ui, x, y, chips, w=26, piles=4):
    """Piles of chips worth this much, standing on y with their middle at x."""
    stacks, h = [], w * .36
    for value, color in CHIP_COLORS:
        n, chips = divmod(chips, value)
        while n and len(stacks) < piles:
            stacks.append((color, min(n, 6)))
            n -= min(n, 6)
    for k, (color, n) in enumerate(stacks):
        cx = x + (k - (len(stacks) - 1) / 2) * w * 1.08
        dark = tuple(int(v * .55) for v in color)
        light = (90, 80, 70) if color[1] > 200 else (244, 238, 222)
        for i in range(n):
            top = y - h - i * h * .52
            ui.box((cx - w / 2, top, w, h), color, h / 2, dark, 1.5)
            for at in (-.27, 0, .27):
                ui.box((cx + at * w - w * .05, top + h * .56, w * .1, h * .3), light, 1)


def about_blinds(cfg):
    small, big = H.blinds_for(cfg["chips"])
    return f"{cfg['chips']:,} chips each · blinds {small}/{big}"


# ---- before the game -------------------------------------------------------------------
class HoldemOptions:
    """The chips to start with, the blinds and how well the computers play, on the right page."""
    typed = None

    @property
    def line(self):
        """The server, if it knows about pro tables."""
        line = self.app.line
        return line if line and line.on and "pro" in line.can and line.purse else None

    @property
    def pro(self):
        return self.app.settings.holdem["tier"] == "pro"

    @property
    def affordable(self):
        """Whether I can sit down at the table as it is set."""
        return not self.pro or bool(self.line) and self.line.purse["chips"] >= self.app.settings.holdem["buy"]

    AMOUNTS = (("buy", "Buy-in", BUYS), ("small", "Small blind", STAKES), ("big", "Big blind", STAKES), ("stake", "Ante", STAKES))

    @staticmethod
    def around(steps, now):
        """The next lower and the next higher choice, or None."""
        return max((s for s in steps if s < now), default=None), min((s for s in steps if s > now), default=None)

    def set_amount(self, key, value):
        cfg = self.app.settings.holdem
        if key == "small":
            cfg["big"] = max(cfg["big"], value)
        cfg[key] = value

    def draw_options(self):
        ui, cfg = self.ui, self.app.settings.holdem
        for k, (tier, label) in enumerate((("casual", "Casual"), ("pro", "Pro"))):
            if ui.button((680 + 255 * k, 192, 245, 44), label, primary=cfg["tier"] == tier, size=20):
                cfg["tier"] = tier
        self.draw_pro() if self.pro else self.draw_casual()

    def draw_casual(self):
        ui, cfg = self.ui, self.app.settings.holdem
        ui.text("Chips for everyone", 680, 264, "display", 24)
        for k, chips in enumerate(H.CHIPS):
            if ui.button((680 + 126 * k, 284, 116, 42), f"{chips:,}", primary=cfg["chips"] == chips, size=18):
                cfg["chips"] = chips
        small, big = H.blinds_for(cfg["chips"])
        ui.text(f"No limit, blinds of {small} and {big}. The last one with chips wins.", 680, 346, "ui", 17, PALE)
        ui.text("The blinds double", 680, 384, "display", 24)
        for k, rise in enumerate(H.RISES):
            if ui.button((680 + 126 * k, 404, 116, 42), f"every {rise}" if rise else "never", primary=cfg["rise"] == rise, size=18):
                cfg["rise"] = rise
        ui.text(f"After every {cfg['rise']} hands, so the game comes to an end." if cfg["rise"] else "The game may take a long time.",
                680, 466, "ui", 17, PALE)
        ui.text("Antes", 680, 506, "display", 24)
        ui.text("Everyone puts in half a small blind before each hand.", 680, 534, "ui", 17, PALE)
        cfg["ante"] = ui.toggle(1126, 508, cfg["ante"])
        ui.text("Computer players", 680, 574, "display", 24)
        for k, (level, words) in enumerate(LEVELS):
            if ui.button((680 + 169 * k, 594, 158, 42), ai.LEVELS[level].name, primary=cfg["level"] == level, size=18):
                cfg["level"] = level
            if cfg["level"] == level:
                prize = self.prize(level)
                ui.text(f"{words[:-1]}. First win today: {prize:,} pro chips." if prize else words, 680, 656, "ui", 16, PALE)

    def prize(self, level):
        """What the first win of the day is worth, or 0 if I had it."""
        purse = self.line and self.line.purse
        return int(purse["daily"] * PRIZES[level]) if purse and level not in purse["beat"] else 0

    def draw_pro(self):
        ui, cfg, line = self.ui, self.app.settings.holdem, self.line
        if not line:
            ui.text("Your pro purse is kept on the server", 680, 280, "display", 24)
            wire = self.app.line
            words = ("The server has to be updated before there are pro tables." if wire and wire.on else
                     "Sign in under Play online. You get chips every day, buy in at the tables with them, "
                     "and whoever has the most at the end of the month is its champion.")
            for k, text in enumerate(ui.wrap(words, "ui", 18, 500)):
                ui.text(text, 680, 320 + 27 * k, "ui", 18, PALE)
            return
        purse = line.purse
        ui.text("Your purse", 680, 266, "display", 24)
        ui.text(f"{purse['chips']:,}", 1180, 264, "display", 34, BRASS, "midright")
        ui.text(f"{purse['daily']:,} chips every day. Highest this month: {purse['high']:,}", 680, 298, "ui", 17, PALE)
        left = [f"{level} {self.prize(level):,}" for level in PRIZES if self.prize(level)]
        ui.text(f"First casual win today against: {', '.join(left)}" if left else "You have won all the extra chips of today.", 680, 322, "ui", 17, PALE)
        ui.line(680, 344, 1180, 344, RULE, 2)
        for k, (key, label, steps) in enumerate(self.AMOUNTS):
            y = 374 + 48 * k
            ui.text(label, 680, y, "display", 22)
            now = cfg[key]
            less, more = self.around(steps, now)
            if ui.button((900, y - 20, 50, 40), "−", less is not None, size=22):
                self.set_amount(key, less)
            ui.text(f"{now:,}" if now else "none", 1040, y, "bold", 21, RED_HOT if key == "buy" and now > purse["chips"] else CREAM, "center")
            if ui.button((1130, y - 20, 50, 40), "+", more is not None, size=22):
                self.set_amount(key, more)
        fit_stakes(cfg)
        ui.text("Pot limit", 680, 566, "display", 22)
        ui.text("no raise is larger than the pot" if cfg["limit"] else "off: bet as much as you have", 820, 568, "ui", 16, PALE)
        cfg["limit"] = ui.toggle(1126, 568, cfg["limit"])
        ui.line(680, 594, 1180, 594, RULE, 2)
        words = "Every computer is easy, medium or hard, and nobody tells you which. You can leave the table with your chips at any time."
        if not self.affordable:
            words = f"You need {cfg['buy']:,} chips for this table. Choose a smaller buy-in, or win some at a casual table."
        for k, text in enumerate(ui.wrap(words, "ui", 17, 500)[:3]):
            ui.text(text, 680, 616 + 24 * k, "ui", 17, PALE if self.affordable else BRASS)


class HoldemSetup(HoldemOptions, RummySetup):
    KEY, TITLE = "holdem", "Texas Hold ’Em"
    LINE = "Two cards of your own, five for everyone, and all the nerve you have."

    stage = None                        # the champion of the last month is announced
    dt = 0.0

    def table(self, players):
        cfg = self.cfg
        return HoldemTable(self.app, players, cfg["chips"], cfg["rise"], cfg["ante"], level=cfg["level"])

    # -- pro --
    @property
    def ready(self):
        return self.affordable

    @property
    def start_label(self):
        return "Sit down" if self.pro else "Start game"

    def start(self, players):
        """Pro tables are kept by the server, even if there are only computers to play with."""
        if not self.pro:
            super().start(players)
            return
        wire = self.app.line
        if wire.room is not None:
            wire.leave()
        wire.create(rules_of(self.cfg), "holdem", alone=len(players) - 1, names=players[1:])
        self.app.go_lobby()

    def update(self, dt):
        self.dt = dt
        line = self.line
        if self.stage or not line or self.app.overlay:
            return
        news = line.purse["news"]
        if not news or not news["ranking"]:
            if self.app.series is not line and (line.purse["ranking"] or line.purse["past"]):
                self.app.series, self.app.overlay = line, "months"      # once after signing in
            return
        entries = [Entry(name, "", "dice" if skin and not back else "cards", skin if skin and not back else back, (body, pips), f"{chips:,} chips")
                   for name, chips, body, pips, skin, back in news["ranking"]]
        self.stage = Podium(self.app, ranked(entries, [row[1] for row in news["ranking"]]),
                            f"{news['ranking'][0][0]} wins {month_name(news['month'])}!", not self.app.SHOW)

    GO_ON = (982, 718, 240, 62), 23             # the button after the champion was announced

    def draw(self):
        self.draw_stage() if self.stage else super().draw()

    def draw_stage(self):
        ui, show, line, (r, size) = self.ui, self.stage, self.app.line, self.GO_ON
        month = line.purse["news"]["month"] if line and line.purse and line.purse["news"] else ""
        show.draw(self.dt, f"The most chips at the end of {month_name(month, True)}. Everyone starts again." if month else "")
        if not show.done:
            if self.app.any_press():
                show.skip()
        elif ui.button(r, "On we go", primary=True, size=size, key=(pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE)):
            if month:
                line.say(t="cheered", month=month)
                line.purse["news"] = None
            self.stage, self.app.series = None, None    # how it stands now comes right after it

    def draw_more(self):
        if self.line and self.ui.button((706, 722, 150, 50), "Pro series", size=18):
            self.app.overlay = "months"

    def draw_months(self):
        """How the race for this month stands, and who won the others."""
        ui, purse = self.ui, self.line and self.line.purse
        if not purse:
            self.app.overlay = None
            return
        ui.box((190, 90, 900, 620), PAPER, 10)
        ui.box((190, 90, 900, 12), (150, 48, 40), 3)
        ui.text(f"Pro series, {month_name(purse['month'], True)}", 226, 142, "handb", 28, INK)
        for text, x in (("chips now", 520), ("highest", 640)):
            ui.text(text, x, 186, "ui", 16, FADED, "midright")
        for i, (name, high, now) in enumerate(purse["ranking"]):
            y = 218 + 40 * i
            ui.text(f"{i + 1}.", 226, y, "hand", 18, FADED)
            ui.text(name, 262, y, "handb", 20, INK)
            ui.text(f"{now:,}", 520, y, "handb", 20, INK, "midright")
            ui.text(f"{high:,}", 640, y, "hand", 18, FADED, "midright")
            ui.line(226, y + 20, 640, y + 20, PAPER_LINE)
        if not purse["ranking"]:
            ui.text("Nobody has played a hand yet.", 226, 222, "hand", 18, FADED)
        ui.text("Champions", 700, 186, "handb", 20, INK)
        peaks = purse["peaks"] or [None] * len(purse["past"])
        for i, ((month, name, chips), peak) in enumerate(list(zip(purse["past"], peaks))[:-7:-1]):
            y = 218 + 56 * i
            ui.text(month_name(month, True), 700, y, "ui", 17, FADED)
            ui.text(ui.fit(name, "handb", 18, 110), 850, y, "handb", 18, INK)
            ui.text(f"{chips:,}", 1054, y, "handb", 18, INK, "midright")
            if peak:
                ui.text(ui.fit(f"highest at any time: {peak[0]}, {peak[1]:,}", "ui", 14, 354), 700, y + 22, "ui", 14, FADED)
        if not purse["past"]:
            ui.text("The first one is crowned on the 1st.", 700, 222, "hand", 17, FADED)
        ui.line(226, 560, 1054, 560, PAPER_LINE, 2)
        ui.text(f"You: {purse['hands']:,} hands played, {purse['won']:,} won, {purse['pot']:,} chips in the best of them", 226, 590, "ui", 18, INK)
        ui.text("Whoever has the most chips when the month ends is its champion, purse and table together.", 226, 620, "ui", 16, FADED)
        if ui.button((894, 644, 160, 46), "Back", primary=True, key=(pygame.K_ESCAPE, pygame.K_RETURN)):
            self.app.overlay = None

    def draw_help(self):
        draw_help(self.app)


def draw_help(app):
    ui = app.ui
    ui.box((150, 40, 980, 720), PAPER, 10)
    ui.text("Texas Hold ’Em", 186, 86, "handb", 28, INK)
    y = 134
    for text in HELP_TEXT:
        for line in ui.wrap(text, "ui", 17, 440):
            ui.text(line, 186, y, "ui", 17, INK)
            y += 25
        y += 9
    ui.text("The hands, best first", 676, 86, "handb", 22, INK)
    for i, (name, words) in enumerate(HANDS):
        ui.text(f"{i + 1}.", 676, 136 + 53 * i, "hand", 16, FADED)
        ui.text(name, 706, 136 + 53 * i, "bold", 18, INK)
        ui.text(words, 706, 159 + 53 * i, "ui", 15, FADED)
    if ui.button((926, 698, 168, 42), "Back", size=17, ink=True, key=(pygame.K_ESCAPE, pygame.K_RETURN)):
        app.overlay = None


# ---- the table ----------------------------------------------------------------------------
class HoldemTable(CardTable):
    KEY, LAST = "holdem", "Last hand"
    KEYS = "F folds, C checks or calls, R raises, arrows change the bet"
    DECK, MUCK, SMALL = (725, 264), (214, 264), 44
    BOARD, MID, STEP = (291, 262), 74, 82               # the cards for everyone
    MINE, BIG = (390, 446), 98                          # my two cards
    BACK, BACK_STEP = 54, 57                            # the cards of others
    PLATE = 164, 58
    POT = 492, 420
    CHIP = 26
    K, DID, ROOM = 1, 14, (216, 216)                    # everything written; what someone did, and the room for mine and theirs
    KNOB = 28                                           # of the slider
    # Where the others sit, clockwise from my left: (middle of the plate, where their bets lie)
    SEATS = {1: [((492, 122), (492, 206))],
             2: [((232, 150), (300, 232)), ((752, 150), (684, 232))],
             3: [((118, 356), (268, 410)), ((492, 122), (492, 206)), ((866, 356), (716, 410))],
             4: [((118, 376), (268, 420)), ((262, 134), (330, 214)), ((722, 134), (654, 214)), ((866, 376), (716, 420))],
             5: [((118, 376), (268, 420)), ((232, 146), (326, 230)), ((492, 122), (492, 206)), ((752, 146), (658, 230)),
                 ((866, 376), (716, 420))]}
    ME_AT = (492, 616), (352, 476)                      # my plate and my bet

    def __init__(self, app, names, chips=1000, rise=10, ante=False, rng=None, level="easy"):
        self.app, self.ui, self.sounds = app, app.ui, app.sounds
        pygame.key.set_repeat(350, 60)
        self.rng = rng or random.Random()
        self.game = H.Holdem(names, chips, rise, ante, rng)
        self.level = ai.LEVELS[level]
        self.art = Art(self.ui)
        self.people, self.bots = [self.ME], len(names) > 1
        self.mode, self.toast, self.news, self.broken = "play", None, [], 0
        self.row, self.lowest = 0, chips        # pots I won one after the other, and the fewest chips I had
        self.new_hand()

    @classmethod
    def online(cls, app, wire):
        """The table of the room we are in, from what the server just said about it."""
        t = cls.__new__(cls)
        t.app, t.ui, t.sounds, t.wire, t.ME = app, app.ui, app.sounds, wire, wire.you
        pygame.key.set_repeat(350, 60)
        t.rng, t.art, t.rules = random.Random(), Art(t.ui), wire.rules
        t.level = None if wire.rules.pro else ai.LEVELS[wire.rules.level]
        t.people = [t.ME] if t.ME >= 0 else []
        t.bots = any(p[1] for p in wire.players)
        t.mode, t.toast, t.news, t.broken = "play", None, [], 0
        t.row, t.lowest = 0, wire.rules.chips
        t.game = Seen([p[0] for p in wire.players], wire.rules, wire.you if t.ME >= 0 else None)
        t.game.take_in(wire.view)
        t.new_hand()
        if wire.step:                           # it was under way already
            t.did, t.news, t.wait = {}, [], 0
            if t.game.phase == H.OVER:
                t.settle(0)
                t.after = t.reveal
            t.flights = []
            t.place()
            for sprite in t.sprites.values():
                sprite.arrive()
        return t

    rules = None                        # of a game online
    leaving = 0.0                       # Leave was clicked once, not long ago

    @property
    def pro(self):
        return bool(self.rules and self.rules.pro)

    @property
    def near(self):
        """Who sits at my end of the table: I do, or the first one if I only watch."""
        return max(0, self.ME)

    def new_hand(self):
        game = self.game
        self.fast = False                       # hurry to the end of this hand
        self.flights = []                       # chips on their way: [chips, from, to, what they go to, delay, seconds]
        self.did = {}                           # player -> what they did last
        self.banner, self.shine = [], set()     # who won, and with which cards
        self.after = 0.0                        # seconds since the hand was over
        self.bet, self.sliding = 0, False       # what I would raise to
        self.sprites = self.pack()
        order = game.around(game.button)
        for k in range(2 * len(order)):
            self.sprites[game.hands[order[k % len(order)]][k // len(order)]].delay = .55 + .1 * k
        self.wait = .55 + .2 * len(order) + .6
        self.tell(f"Hand {game.hand_no}: {self.name(game.button)} {'have' if game.button == self.ME else 'has'} the button.")
        if game.hand_no > 1 and game.rise and game.until_rise == game.rise:
            self.say(f"The blinds go up to {game.small:,} and {game.big:,}.")
            self.sounds.play("ring", .5)
        if game.ante_now:
            for p in game.dealt:
                self.fly(min(game.ante_now, game.put[p]), self.seat(p)[0], self.POT, "pot")
        self.sounds.play("chips")
        for p, what in ((game.sb, "Small blind"), (game.bb, "Big blind")):
            if game.bets[p]:
                self.fly(game.bets[p], *self.seat(p), ("bet", p))
            self.did[p] = f"{what} {game.bets[p]:,}"

    def pack(self):
        """All cards in the deck; from 52 up is what stands for one that is not known here."""
        return {c: Sprite(*self.DECK, self.SMALL) for c in range(100)}

    # -- where everything is --
    @property
    def view(self):
        """Everybody but me, clockwise from my left."""
        n = len(self.game.names)
        return [(self.near + k) % n for k in range(1, n)]

    def seat(self, p):
        """(middle of their plate, where their bets lie)"""
        others = self.view
        return self.ME_AT if p == self.near else self.SEATS[len(others)][others.index(p)]

    def emote_at(self, p):
        return self.seat(p)[0]

    def cards_of(self, p):
        """[(x, y, width)] of the two cards of a player."""
        if p == self.near:
            return [(self.MINE[0] + (self.BIG + 8) * i, self.MINE[1], self.BIG) for i in range(2)]
        (x, y), _ = self.seat(p)
        left = x - (self.BACK_STEP + self.BACK) / 2
        return [(left + self.BACK_STEP * i, y - self.PLATE[1] / 2 - self.BACK * TALL + 14, self.BACK) for i in range(2)]

    def shown(self, p):
        """Whether everyone may see the cards of p."""
        game = self.game
        return p in game.live and game.showing and (game.phase != H.OVER or p in game.values)

    def place(self):
        """Give every card its goal. Returns them in the order they are painted."""
        game, order, backs = self.game, [], self.backs
        pack = backs[game.button]

        def put(card, x, y, w, face, back=pack):
            s = self.sprites[card]
            s.goal, s.back = (x, y, w, face), back
            order.append(card)
        for card in game.deck:
            put(card, *self.DECK, self.SMALL, 0)
        muck = [*game.burnt, *(c for p in game.dealt if p in game.folded for c in game.hands[p])]
        for i, card in enumerate(muck):
            put(card, self.MUCK[0] + i * 1.5, self.MUCK[1] - i * 1.2, self.SMALL, 0)
        for p in game.live:
            for card, spot in zip(game.hands[p], self.cards_of(p)):
                put(card, *spot, int(p == self.ME or self.shown(p)), backs[p])
        for i, card in enumerate(game.board):
            put(card, self.BOARD[0] + self.STEP * i, self.BOARD[1], self.MID, 1)
        return order

    # -- chips on their way --
    def fly(self, chips, start, end, to, delay=0.0):
        self.flights.append([chips, start, end, to, delay, 0.0])

    def there(self, chips, what):
        """How much of it has arrived already."""
        return max(0, chips - sum(f[0] for f in self.flights if f[3] == what))

    # -- moves, by anyone --
    @property
    def mine(self):
        return (self.game.current == self.ME and self.wait <= 0 and self.mode == "play"
                and (not self.wire or self.wire.on and self.asked <= 0))

    def act(self, do, to=0):
        if self.wire:
            self.ask(do, to=int(to))
            return
        game, who = self.game, self.game.current
        opened = game.high > 0
        chips = game.act(do, to)
        if chips is not None:
            self.report(do, who, chips, to, opened)

    def report(self, do, who, chips, to, opened):
        """Show and tell what someone did."""
        game, me = self.game, who == self.ME
        name, s = self.name(who), "" if me else "s"
        left = game.stacks[who] + (game.back[1] if game.back and game.back[0] == who else 0)
        if do == H.FOLD:
            words, self.did[who] = f"{name} fold{s}.", "Folds"
            self.sounds.play("pick")
        elif do == H.CHECK:
            words, self.did[who] = f"{name} check{s}.", "Checks"
            self.sounds.play("knock")
        else:
            if do == H.CALL:
                words, self.did[who] = f"{name} call{s} {chips:,}.", f"Calls {chips:,}"
            elif opened:
                words, self.did[who] = f"{name} raise{s} to {to:,}.", f"Raises to {to:,}"
            else:
                words, self.did[who] = f"{name} bet{s} {to:,}.", f"Bets {to:,}"
            if not left:
                words, self.did[who] = f"{words[:-1]}, all in!", f"All in {game.put[who]:,}"
                self.sounds.play("slam", .4)
            self.sounds.play("chips")
            self.fly(chips, *self.seat(who), ("bet", who))
        self.tell(words)
        if game.back:                           # what nobody called goes home again
            p, extra = game.back
            seat, bet = self.seat(p)
            self.fly(extra, bet, seat, ("stack", p), .55)
        self.bet = 0
        self.wait = self.rng.uniform(.7, 1.3) if game.current is not None else 1.0
        if game.current == self.ME:
            self.wait = .35

    # -- online --
    def follow(self, event, view):
        """Someone did something. The view says how things stand after it."""
        game, do, who, bets = self.game, event["do"], event["who"], list(self.game.bets)
        if who is not None:
            number(who, 0, len(game.names))
        for card, before in game.take_in(view).items():
            old, new = self.sprites[before], Sprite(0, 0, 0)
            new.x, new.y, new.w, new.face, new.back, new.goal = old.x, old.y, old.w, old.face, old.back, old.goal
            self.sprites[card] = new
        if who == self.ME or do == "deal":
            self.asked = 0
        if do == "deal":
            self.new_hand()
        elif do == "go":
            self.went_on(bets)
        elif do == "quit":
            self.did[who] = "Left"
            self.tell(f"{self.name(who)} left the table.")
            self.say(f"{self.name(who)} left the table.")
            self.sounds.play("pick")
            self.wait = max(self.wait, .6)
        elif do == "buy":
            self.did[who] = f"Buys in for {game.chips:,}"
            self.tell(f"{self.name(who)} {'buy' if who == self.ME else 'buys'} in again for {game.chips:,}.")
            self.sounds.play("chips")
        elif do in (H.FOLD, H.CHECK, H.CALL, H.RAISE):
            self.report(do, who, number(event["chips"], 0, Seen.MOST), number(event["to"], 0, Seen.MOST), event["opened"] is True)
        else:
            raise ValueError("unknown move")

    def go_on(self):
        bets = list(self.game.bets)
        self.game.go_on()
        self.went_on(bets)

    def went_on(self, bets):
        """The bets go into the pot, and then come the next cards or the result."""
        game = self.game
        phase = game.phase
        moved = [p for p in game.dealt if bets[p]]
        for p in moved:
            self.fly(bets[p], self.seat(p)[1], self.POT, "pot")
        if moved:
            self.sounds.play("chips", .7)
        later = .45 if moved else 0
        if phase == H.OVER:
            self.settle(later)
            return
        self.did = {p: d for p, d in self.did.items() if p in game.folded or not game.stacks[p]}
        new = game.board[-(3 if phase == H.FLOP else 1):]
        self.sprites[game.burnt[-1]].delay = later
        for i, card in enumerate(new):
            self.sprites[card].delay = later + .35 + .16 * i
        self.sounds.play("pick")
        self.tell(f"The {phase}: {'  '.join(map(self.short, new))}")
        self.wait = later + .35 + .16 * len(new) + (1.5 if game.showing else .75)

    @staticmethod
    def short(card):
        return "A23456789TJQK"[card % 13].replace("T", "10") + "♠♥♣♦"[card // 13]

    def settle(self, later):
        """The hand is over: tell who won, and send them the chips."""
        game = self.game
        self.banner, self.shine = [], set()
        for p, value in game.values.items():
            self.did[p] = H.describe(value)
        won = []                                # pots with the same winners are told as one
        for chips, who in game.results:
            if won and won[-1][1] == who:
                won[-1][0] += chips
            else:
                won.append([chips, who])
        for k, (chips, who) in enumerate(won):
            with_ = f" with {self.lower(H.describe(game.values[who[0]]))}" if game.values else ""
            pot = "" if len(won) == 1 else "the main pot, " if k == 0 else "the side pot, "
            verb = "win" if who == [self.ME] else "wins" if len(who) == 1 else "share"
            line = f"{' and '.join(map(self.name, who))} {verb} {pot}{chips:,}{with_}"
            self.banner.append(line)
            self.tell(line + ".")
            if game.values:
                for p in who:
                    self.shine.update(H.best_five(game.hands[p] + game.board))
        reveal = later + (1.4 if game.values else .3)
        for p in game.dealt:
            if game.won[p]:
                self.fly(game.won[p], self.POT, self.seat(p)[0], ("stack", p), reveal)
        self.reveal = reveal
        self.wait = reveal + .6
        for p in game.dealt:
            if p in game.gone:
                self.did[p] = f"Out: {self.rank(p)}"
                self.tell(f"{self.name(p)} {'are' if p == self.ME else 'is'} out, in {self.rank(p)} place.")
        self.score()

    @staticmethod
    def lower(text):
        """'a pair of tens', and 'three tens' or 'ace high'"""
        return ("a " if text.startswith(("Pair", "Straight", "Flush", "Full", "Royal")) else "") + text[0].lower() + text[1:]

    def rank(self, p):
        """'3rd'"""
        game = self.game
        return place_name(1 + sum(game.standing(q) > game.standing(p) for q in range(len(game.names))))

    def next_hand(self):
        self.game.deal()
        self.new_hand()

    # -- records --
    def score(self):
        game, me = self.game, self.ME
        if me not in game.dealt:
            return
        if me in game.royals and not self.wire:                     # online the server sees it
            self.app.earn("royal flush")
        self.row = self.row + 1 if game.won[me] > 0 and any(me in who for _, who in game.results) else 0
        self.lowest = min(self.lowest, game.stacks[me])
        if game.won[me]:
            others = [game.names[p] for p in game.live if p != me]
            self.record("h_pot", game.won[me], me, f"against {', '.join(others)}" if others else "everyone folded")
            self.record("h_row", self.row, me, f"up to hand {game.hand_no}")
            if game.values:
                five = sorted(H.best_five(game.hands[me] + game.board), key=H.height, reverse=True)
                self.record("h_hand", hand_number(game.values[me]), me, " ".join(map(self.short, five)))
        if game.winners == [me]:
            rest = f"{len(game.names) - 1} beaten, {game.chips:,} chips each"
            self.record("h_quick", game.hand_no, me, rest)
            self.record("h_beaten", len(game.names) - 1, me, f"in {game.hand_no} hands")
            self.record("h_low", self.lowest, me, f"started with {game.chips:,}")
            if self.bots and not self.wire and self.app.line:       # online the server knows
                self.app.line.say(t="won", game="holdem", level=self.level.name.lower())
            if self.bots and not self.wire:
                self.app.beat("holdem", self.level.name.lower())
            if self.bots and self.level:
                self.record("h_level", list(ai.LEVELS.values()).index(self.level) + 1, me, rest)

    # -- time --
    def think(self):
        self.act(*ai.choose(self.game, self.rng, self.level))

    def update(self, dt):
        if self.wire:
            self.asked = max(0, self.asked - dt)
            self.listen()
            if self.app.scene is not self:
                return
        if self.fast:
            dt *= 4
        self.leaving = max(0, self.leaving - dt)
        game = self.game
        for s in self.sprites.values():
            s.update(dt)
        for f in self.flights:
            if f[4] > 0:
                f[4] -= dt
            else:
                f[5] += dt
        if any(f[5] >= .4 and f[3][0] == "stack" for f in self.flights):
            self.sounds.play("chips")
        self.flights = [f for f in self.flights if f[5] < .4]
        if self.toast:
            self.toast[1] -= dt
            if self.toast[1] <= 0:
                self.toast = None
        if self.mode != "play":
            return
        if game.phase == H.OVER:
            before, self.after = self.after, self.after + dt
            if before < self.reveal <= self.after and self.ME >= 0 and game.won[self.ME]:
                self.sounds.play("bank")
        self.wait -= dt
        if self.wait > 0:
            return
        if game.phase == H.OVER:
            if game.winners:
                if self.after > self.reveal + 3:
                    self.mode = "over"
            elif self.wire:
                pass                            # the server deals
            elif self.ME in game.gone and self.after > self.reveal + 2.5:
                self.next_hand()                # I only watch
        elif self.wire:
            pass
        elif game.current is None:
            self.go_on()
        elif game.current != self.ME:
            self.think()

    def skip_game(self):
        """I am out, and only want to know who wins."""
        game, level = self.game, replace(self.level, tries=20)
        while not game.winners:
            if game.phase == H.OVER:
                game.deal()
            elif game.current is None:
                game.go_on()
            else:
                game.act(*ai.choose(game, self.rng, level))
        self.flights, self.did = [], {}
        self.sprites = self.pack()
        self.settle(0)
        self.flights = []
        self.place()
        for s in self.sprites.values():
            s.arrive()
        self.mode = "over"

    # -- painting --
    def backdrop(self):
        app, ui = self.app, self.ui
        if "holdem" not in app._backdrops:
            real, page = ui.screen, app.wood_page()
            ui.screen = page
            x, y, w, h = RAIL
            app.soft_shadow(RAIL, 18, 12, radius=h / 2)
            ui.box(RAIL, (92, 52, 36), h / 2, (146, 98, 66), 3)
            ui.box((x + 10, y + 9, w - 20, h - 18), (58, 32, 23), h / 2)
            inner = x + 24, y + 22, w - 48, h - 44
            r = ui.rect(inner)
            ui.screen = page.copy()             # cloth, cut to the shape of the table
            app.tray(inner, inner)
            cloth = pygame.Surface(r.size, pygame.SRCALPHA)
            cloth.blit(ui.screen, (0, 0), r)
            ui.screen = page
            shape = pygame.Surface(r.size, pygame.SRCALPHA)
            pygame.draw.rect(shape, (255, 255, 255), shape.get_rect(), border_radius=r.h // 2)
            cloth.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            page.blit(cloth, r)
            app.paper(PAD)
            ui.screen = real
            app._backdrops["holdem"] = page
        return app._backdrops["holdem"]

    def draw(self):
        ui = self.ui
        ui.screen.blit(self.backdrop(), (0, 0))
        self.draw_table()
        self.draw_pad()
        if self.mode == "play":
            self.draw_controls()

    def draw_table(self):
        game, ui = self.game, self.ui
        order = self.place()
        for i in range(5):                      # where the cards will lie
            ui.box((self.BOARD[0] + self.STEP * i, self.BOARD[1], self.MID, self.MID * TALL), (19, 66, 63), 8)
        over = game.phase == H.OVER and self.after > self.reveal - .4
        glow = self.shine if over else set()
        rest = []
        skip = set(game.deck[:-2])
        for card in order:
            s = self.sprites[card]
            if card in skip and not s.moving:
                continue
            if s.moving:
                rest.append(card)
            else:
                self.paint_card(card, BRASS if card in glow else None)
                if glow and s.face == 1 and card not in glow:
                    ui.box((s.x, s.y, s.w, s.w * TALL), (20, 24, 26), 6, alpha=120)
        for p in range(len(game.names)):
            self.draw_plate(p)
        for card in rest:
            self.paint_card(card)
        self.draw_chips()
        self.draw_banner(over)

    def draw_plate(self, p):
        ui, game, k, small = self.ui, self.game, self.K, self.DID
        (x, y), _ = self.seat(p)
        (w, h), me = self.PLATE, p == self.near
        now, out = game.current == p and self.mode == "play", p not in game.dealt
        fade = 110 if out or p in game.folded else 255
        won = game.phase == H.OVER and game.won[p] and self.after > self.reveal
        ui.box((x - w / 2, y - h / 2, w, h), FELT_DARK, 14, BRASS if now or won else (12, 46, 45), 3 if now else 2, 255 if fade == 255 else 170)
        ui.text(ui.fit(self.name(p), "bold", 17 * k, w - 20), x, y - 13 * k, "bold", 17 * k, BRASS if now or won else CREAM, "center", fade)
        chips = self.there(game.stacks[p], ("stack", p))
        ui.text(f"{chips:,}" if chips or not out else "out", x, y + 11 * k, "bold", 18 * k, PALE, "center", fade)
        if p == game.button and self.mode == "play":
            bx = x + w / 2 - 4
            ui.box((bx - 14 * k, y - h / 2 - 12 * k, 28 * k, 28 * k), (250, 248, 240), 14 * k, (120, 112, 100), 2)
            ui.text("D", bx, y - h / 2 + k, "bold", 17 * k, DARK, "center")
        did = self.did.get(p)
        waits = game.phase == H.OVER and game.values and self.after < self.reveal - .4 and p in game.values
        if did and not waits:
            room = self.ROOM[not me]
            while small > self.DID * .8 and ui.width(did, "bold", small) > room:
                small -= 1
            did = ui.fit(did, "bold", small, room)
            wide, tall = ui.width(did, "bold", small) + 22, small * 1.68
            top = y + h / 2 - 6
            if me:
                ui.box((x + w / 2 + 12, y - tall / 2, wide, tall), (30, 84, 80), tall / 2, alpha=fade)
                ui.text(did, x + w / 2 + 12 + wide / 2, y - 1, "bold", small, CREAM, "center", fade)
            else:
                ui.box((x - wide / 2, top, wide, tall), (30, 84, 80), tall / 2, alpha=fade)
                ui.text(did, x, top + tall / 2 - 1, "bold", small, CREAM, "center", fade)

    def draw_chips(self):
        """Bets, the pot and whatever is on its way."""
        ui, game, k = self.ui, self.game, self.K
        for p in game.dealt:
            bet = self.there(game.bets[p], ("bet", p))
            if bet:
                x, y = self.seat(p)[1]
                draw_chips(ui, x, y, bet, self.CHIP)
                ui.text(f"{bet:,}", x, y + 12 * k, "bold", 16 * k, CREAM, "center")
        if game.phase != H.OVER:
            pot = self.there(game.middle, "pot")
        else:                                   # it is there until it is on its way to the winner
            pot = self.there(game.pot, "pot") if self.after < self.reveal else 0
        if pot:
            x, y = self.POT
            pots = [chips for chips, _ in game.pots()] if game.phase != H.OVER and not any(game.bets) else [c for c, _ in game.results]
            text = f"Pot {pot:,}"
            if len(pots) > 1 and sum(pots) == pot:
                text = f"Pot {pots[0]:,}  ·  side {'  ·  '.join(f'{c:,}' for c in pots[1:])}"
            draw_chips(ui, x, y - 6, pot, self.CHIP, 6)
            ui.text(text, x, y + 10 * k, "bold", 18 * k, BRASS, "center")
        for chips, start, end, _, delay, t in self.flights:
            if delay <= 0:
                u = min(1, t / .4)
                u = u * u * (3 - 2 * u)
                draw_chips(ui, start[0] + (end[0] - start[0]) * u, start[1] + (end[1] - start[1]) * u, chips, self.CHIP)

    def pill(self, text, x, y, size, room):
        ui = self.ui
        text = ui.fit(text, "bold", size, room)
        w, h = ui.width(text, "bold", size) + size * 2.4, size * 2.05
        ui.box((x - w / 2, y - h / 2, w, h), BRASS, h / 2, (122, 84, 34), 2)
        ui.text(text, x, y - 1, "bold", size, DARK, "center")

    def draw_banner(self, over):
        if over:
            for i, line in enumerate(self.banner[:3]):
                self.pill(line, self.POT[0], self.POT[1] - 18 + 40 * i, 19, 640)
        elif self.toast:
            self.pill(self.toast[0], self.POT[0], self.BOARD[1] - 30, 18, 640)

    @property
    def facts(self):
        """[(what, how much)] about this table."""
        game = self.game
        lines = [("Blinds", f"{game.small:,} / {game.big:,}")]
        if self.pro:
            if self.ME >= 0 and self.wire.purse:
                lines.insert(0, ("Your purse", f"{self.wire.purse['chips']:,}"))
            lines.append(("Buy-in", f"{game.chips:,}"))
            lines.append(("Limit", "the pot" if game.limit else "none"))
        if game.ante_now:
            lines.append(("Ante", f"{game.ante_now:,}"))
        if game.rise:
            n = game.until_rise - 1
            lines.append(("They double", "after this hand" if n == 0 else f"in {n + 1} hands"))
        return lines

    def draw_pad(self):
        """How things stand, and what happened."""
        ui, lines = self.ui, self.facts
        x, y, w, h = PAD
        ui.text("Hold ’Em", x + 18, y + 38, "handb", 25, INK)
        ui.text(f"hand {self.game.hand_no}", x + w - 18, y + 41, "hand", 16, FADED, "midright")
        for i, (what, value) in enumerate(lines):
            cy = y + 78 + 31 * i
            ui.text(what, x + 18, cy, "ui", 16, FADED)
            ui.text(value, x + w - 18, cy, "handb", 17, INK, "midright")
            ui.line(x + 18, cy + 16, x + w - 18, cy + 16, PAPER_LINE)
        rows = [(i, row) for i, line in enumerate(self.news) for row in ui.wrap(line, "ui", 15, w - 36)]
        top = y + 78 + 31 * len(lines) + 18
        most = int((y + h - top - 10) // 22)
        for k, (i, row) in enumerate(rows[-most:]):
            ui.text(row, x + 18, top + 22 * k, "ui", 15, INK if i == len(self.news) - 1 else FADED)

    def tell(self, text):
        self.news = [*self.news, text][-26:]

    # -- what I can do --
    def hint(self):
        game = self.game
        if self.ME < 0:
            return f"You are watching. {game.names[game.current]} is thinking…" if game.current is not None else "You are watching."
        if self.wire and not self.wire.on:
            return "Connection lost. Trying again…"
        if self.pro and self.ME in game.gone and not game.winners:
            return "You have no chips at this table. Buy in again, or leave." if self.may_buy else "You have no chips left at this table."
        if self.ME in game.gone and self.ME not in game.dealt or self.ME in game.gone and game.phase == H.OVER:
            return f"You are out, in {self.rank(self.ME)} place. The others play on."
        if game.phase == H.OVER:
            return "The next hand comes in a moment." if self.wire and self.after > self.reveal and not game.winners else ""
        if game.showing:
            return "Nobody can bet any more. The rest of the cards decide."
        if self.mine:
            call = game.to_call
            return "Your turn: check, or bet." if not call else f"Your turn: it is {call:,} to call, for a pot of {game.pot:,}."
        if self.ME in game.folded:
            return "You folded. The others play this hand out."
        if game.current in (None, self.ME):
            return ""
        away = self.wire and not self.wire.players[game.current][4] and not self.wire.players[game.current][1]
        return f"{game.names[game.current]} is {'away' if away else 'thinking'}…"

    @property
    def may_buy(self):
        """Whether I can have new chips now: between two hands, and only at a pro table."""
        game, purse = self.game, self.pro and self.ME >= 0 and self.wire.purse
        return bool(purse and purse["chips"] >= game.chips and game.phase == H.OVER and not game.stacks[self.ME] and not game.winners)

    @property
    def holding(self):
        """What I have so far."""
        game = self.game
        if self.ME not in game.live or game.phase == H.PRE or any(self.sprites[c].delay > 0 for c in game.board):
            return ""
        return H.describe(H.strength(game.hands[self.ME] + game.board))

    def limits(self):
        """(least, most) I may raise to, with my bet kept between them."""
        least, most = self.game.raise_range
        self.bet = max(least, min(most, self.bet or least))
        return least, most

    def bets(self):
        """[(label, what to raise to)]: quick choices."""
        game = self.game
        least, most = game.raise_range
        pot = game.pot + game.to_call
        whole = most == game.bets[self.ME] + game.stacks[self.ME]
        found = [("Min", least), ("½ pot", game.high + pot // 2), ("Pot", game.high + pot), ("All in" if whole else "Most", most)]
        return [(label, max(least, min(most, to))) for label, to in found]

    def raise_label(self, to, most):
        return f"All in {to:,}" if to == self.game.bets[self.ME] + self.game.stacks[self.ME] else f"{'Raise to' if self.game.high else 'Bet'} {to:,}"

    @property
    def steps(self):
        """[(label, what it does, whether it can be, whether it stands out)] when I am not betting, or else None."""
        game = self.game
        if self.ME < 0:
            return [("Stop watching", self.quit_game, True, False)]
        out, over = self.ME in game.gone, game.phase == H.OVER
        if self.wire and (over or out or self.ME in game.folded):
            found = []
            if self.may_buy:
                found.append((f"Buy in: {game.chips:,}", lambda: self.ask("buy"), self.asked <= 0, True))
            if over and self.after > self.reveal and not game.winners and [p[4] for p in self.wire.players].count(True) == 1:
                found.append(("Next hand", lambda: self.wire.play("next"), self.wire.on, not found))
            return found
        if over and (self.after < self.reveal or game.winners):
            return []
        if out:
            return [("See who wins", self.skip_game, True, True)]
        if over:
            return [("Next hand", self.next_hand, True, True)]
        if self.ME in game.folded:
            return [("Hurry…" if self.fast else "Hurry up", self.hurry, not self.fast, False)]
        return None

    def hurry(self):
        self.fast = True

    def draw_controls(self):
        ui, game = self.ui, self.game
        ui.text(self.hint(), 32, 666, "bold", 18, BRASS if self.mine else SOFT)
        if self.holding and game.phase != H.OVER:
            ui.text(self.holding, 612, 516, "bold", 18, CREAM)
        keys = [("Rules", "scoring"), ("Menu", "menu")]
        if self.app.talks:
            keys.insert(1, (self.app.chat_label, "chat"))
        if self.pro and self.ME >= 0:
            keys.append(("Sure?" if self.leaving else "Leave", "leave"))
        wide = (288 - self.app.emoji_room) / len(keys)
        for k, (label, what) in enumerate(keys):
            if ui.button((980 + wide * k, 742, wide - 6, 42), label, primary=what == "chat" and bool(self.app.line.news) or label == "Sure?",
                         size=16 if len(keys) < 4 else 14):
                self.kick = None
                if what == "leave":
                    self.get_up()
                else:
                    self.app.overlay = what
                return
        steps = self.steps
        if steps is None:
            self.draw_betting()
            return
        for k, (label, do, can, first) in enumerate(steps):
            keys = () if self.ME < 0 else (pygame.K_RETURN, pygame.K_SPACE) if len(steps) == 1 else ((pygame.K_RETURN, pygame.K_SPACE)[k],)
            if ui.button((598, 700, 92, 66) if k else (700, 700, 258, 66), label.split()[0] if k else label, can, first, 21, keys):
                do()
                return

    def draw_betting(self):
        ui, game, mine = self.ui, self.game, self.mine
        call = game.to_call if mine else 0
        if ui.button((28, 700, 140, 66), "Fold", mine and bool(call), size=20, key=(pygame.K_f,)):
            self.act(H.FOLD)
            return
        label = f"Call {call:,}" if call else "Check"
        if call and call == game.stacks[self.ME]:
            label = f"All in {call:,}"
        if ui.button((178, 700, 190, 66), label, mine, bool(call) or not mine, 20, (pygame.K_c,)):
            self.act(H.CALL if call else H.CHECK)
            return
        may = mine and game.can_raise
        if not may:
            self.sliding = False
            ui.button((378, 700, 200, 66), "Raise", False, size=20)
            return
        least, most = self.limits()
        for k, (label, to) in enumerate(self.bets()):
            if ui.button((598 + 91 * k, 650, 84, 38), label, size=15):
                self.bet = to
        step = max(1, game.small)
        if ui.take((pygame.K_RIGHT, pygame.K_UP)):
            self.bet = min(most, self.bet + step)
        if ui.take((pygame.K_LEFT, pygame.K_DOWN)):
            self.bet = max(least, self.bet - step)
        self.slide((602, 712, 350, 44), least, most, step)
        if ui.button((378, 700, 200, 66), self.raise_label(self.bet, most), size=20, key=(pygame.K_r,)):
            self.act(H.RAISE, self.bet)

    def slide(self, r, least, most, step):
        """A slider for the bet; finer at its lower end."""
        ui, (x, y, w, h) = self.ui, r
        knob = self.KNOB
        grabbed = self.grabbed(r)
        self.sliding = grabbed or self.sliding and ui.held
        if self.sliding and most > least and ui.mouse[0] >= 0:
            u = max(0, min(1, (ui.mouse[0] - x - knob / 2) / (w - knob)))
            want = least + (most - least) * u * u
            self.bet = most if u > .985 else least if u < .015 else max(least, min(most, round(want / step) * step))
        u = ((self.bet - least) / (most - least)) ** .5 if most > least else 1
        cy, thin = y + h / 2, knob * .36
        ui.box((x, cy - thin / 2, w, thin), (40, 26, 20), thin / 2, (110, 78, 56), 1.5)
        ui.box((x, cy - thin / 2, knob / 2 + (w - knob) * u, thin), BRASS, thin / 2)
        ui.box((x + (w - knob) * u, cy - knob / 2 - 1, knob, knob + 2), CREAM, knob / 2, (122, 84, 34), 2)

    def grabbed(self, r):
        return self.ui.clicked(r)

    def get_up(self):
        """Leave a pro table, asking first if there is something to lose."""
        game = self.game
        lost = game.put[self.ME] if self.ME in game.live and game.phase != H.OVER else 0
        if lost and not self.leaving:
            self.leaving = 4.0
            self.say(f"That folds your hand, and the {lost:,} you put in are lost. Press again to leave.", 4)
            return
        self.quit_game()

    # -- the show, and after the game --
    def versus(self):
        game = self.game
        if self.wire:
            return Versus(self.app, self.entries, "Texas Hold ’Em", about(self.rules), "Shuffle up and deal!")
        computers = f" · {self.level.name.lower()} computers" if self.bots else ""
        return Versus(self.app, self.entries, "Texas Hold ’Em", about_blinds({"chips": game.chips}) + computers, "Shuffle up and deal!")

    @property
    def podium(self):
        game = self.game
        if self.mode != "over" or self.details:
            return None
        if self.stage is None:
            won = game.winners[0]
            entries = [e._replace(name=self.name(p), score=f"{game.stacks[p]:,} chips" if p == won else f"hand {game.gone[p][0]}")
                       for p, e in enumerate(self.entries)]
            self.stage = Podium(self.app, ranked(entries, [game.standing(p) for p in range(len(game.names))]),
                                "You win!" if won == self.ME else f"{game.names[won]} wins!", not self.app.SHOW)
        return self.stage

    @property
    def praise(self):
        return f"{self.broken} new record{'s' if self.broken > 1 else ''} in this game" if self.broken else ""

    def draw_result(self, dt):
        if self.podium:
            self.draw_podium(dt)
        elif self.ui.button((700, 700, 258, 66), "Back", primary=True, size=21, key=(pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE)):
            self.details = False

    def play_again(self):
        if self.wire:
            self.wire.say(t="start")            # the answer brings everyone to a new table
            return
        game = self.game
        self.app.scene = type(self)(self.app, game.names, game.chips, game.rise, game.ante, level=self.level.name.lower())
        self.app.introduce()

    @property
    def leave_label(self):
        return "Change setup" if not self.wire else "Leave table" if self.pro or not self.decides else "Back to room"

    def leave_result(self):
        self.end_for_all() if self.wire and self.decides and not self.pro else self.quit_game()

    def draw_help(self):
        draw_help(self.app)

    def quit_game(self):
        """Leave the table. Online the others play on."""
        if self.wire:
            self.wire.leave()
        if self.wire and not (self.pro and self.ME >= 0):
            self.app.go_lobby()
        else:
            self.app.go_holdem()


def hand_number(value):
    """What a hand is worth as one number, for the record book."""
    number = 0
    for v in (*value, 0, 0, 0, 0, 0)[:6]:
        number = number * 15 + v
    return number


def hand_words(number):
    value = []
    for _ in range(6):
        number, v = divmod(number, 15)
        value.insert(0, v)
    while len(value) > 1 and not value[-1]:
        value.pop()
    return H.describe(tuple(value))
