"""Spades on the PC: choosing what to play, and the table."""
import random

import pygame

from . import spades as S
from . import spades_ai as ai
from .rummy_table import FELT, NAMES, PAD, PALE, RULE, TALL, TRAY, Art, CardTable, RummySetup, Sprite
from .spades_match import CARDS, Seen, SpadesRules, number
from .show import Podium, Versus, ranked
from .ui import BRASS, CREAM, DARK, FADED, FELT_DARK, INK, PAPER, PAPER_LINE, RED, SOFT, H

BIG, MID, HELD = 92, 86, 34                         # widths of cards in my hand, on the table, and held by others
HAND = (30, 668, 920)
MIDDLE = (492, 296)                                 # of the trick
OFFSET = ((0, 76), (-112, 0), (0, -76), (112, 0))   # the card of each place from there: mine, left, across, right
PLATE = (236, 112)
PLATES = ((374, 500), (46, 240), (374, 42), (702, 240))
SWEEP = .45                                         # seconds a trick takes to go to whoever won it
LEVELS = (("easy", "Plays one trick at a time, and forgets what has gone."),
          ("medium", "Remembers the cards, and stays away from bags."),
          ("hard", "Bids with care, and goes after your bid and your nil."))
HELP = ("Partners sit across from each other. Everyone bids once, from the dealer’s",
        "left, how many of the 13 tricks they will take. The two bids are added up.",
        "Whoever bid first leads first. Follow suit if you can; otherwise play any card.",
        "The highest card of the suit that was led wins, unless a spade was played:",
        "then the highest spade does. The winner leads the next trick.",
        "Spades cannot be led until one was played, or you hold nothing else.",
        "Made the bid: 10 for each trick you bid, and 1 for each trick more, a bag.",
        "Every 10 bags cost 100. Bags are kept from hand to hand.",
        "Short of the bid: you lose 10 for each trick you bid.",
        "Nil, a bid of none: 100 if you take no trick, and 100 off if you take one.",
        "The tricks of a nil that failed count toward the partner’s bid.",
        "Blind nil, before you see your cards: 200 either way. It is offered to",
        "a side that is at least 100 behind.",
        "The first side to the target wins, and the higher score if both get there.",
        "Jokers (house rule): the big and the little joker are the two highest spades,",
        "and the 2 of hearts and the 2 of clubs are left out.")
HELP_TEXT = []                                      # one text per rule, for a narrower page
for _line in HELP:
    if HELP_TEXT and not HELP_TEXT[-1].endswith("."):
        HELP_TEXT[-1] += " " + _line
    else:
        HELP_TEXT.append(_line)
PARTNER = "your partner"


def rules_of(cfg):
    """The settings as rules for a game online."""
    return SpadesRules(cfg["target"], cfg["level"], cfg["jokers"])


def about_rules(rules):
    """'to 500 with jokers, easy computers'"""
    return f"to {rules.target:,}{' with jokers' if rules.jokers else ''}, {rules.level} computers"


def bid_name(n, blind=False):
    return "blind nil" if blind else "nil" if n == 0 else f"{n}"


# ---- before the game ----------------------------------------------------------------------
class SpadesOptions:
    """What to play to, the computers and the jokers, on the right page."""
    affordable = True
    typed = None                                    # the target while it is being typed

    @property
    def cfg(self):
        return self.app.settings.spades

    def set_target(self, points):
        self.cfg["target"] = max(50, min(10_000, points))

    def draw_options(self):
        ui, cfg = self.ui, self.cfg
        ui.text("Play to", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        if self.typed is not None:
            self.typed = "".join(ch for ch in ui.typing(self.typed, 5) if ch.isdigit())
        hit = ui.field((680, 270, 150, 50), f"{cfg['target']}" if self.typed is None else self.typed, self.typed is not None)
        ui.text("points", 846, 294, "ui", 19)
        done = self.typed is not None and (ui.take((pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB)) or ui.click and not hit)
        if done:
            if self.typed:
                self.set_target(int(self.typed))
            self.typed = None
        elif hit:
            self.typed = ""
        for k, points in enumerate((200, 300, 500, 1000)):
            if ui.button((680 + 126 * k, 344, 116, 46), f"{points:,}", primary=cfg["target"] == points, size=18):
                self.set_target(points)
                self.typed = None
        ui.text("The first side to get there wins.", 680, 420, "ui", 17, PALE)
        ui.text("Computer players", 680, 470, "display", 26)
        ui.line(680, 496, 1180, 496, RULE, 2)
        for k, (level, about) in enumerate(LEVELS):
            if ui.button((680 + 169 * k, 512, 158, 46), ai.LEVELS[level].name, primary=cfg["level"] == level, size=18):
                cfg["level"] = level
            if cfg["level"] == level:
                ui.text(about, 680, 582, "ui", 17, PALE)
        ui.text("Jokers", 680, 630, "display", 24)
        ui.text("House rule: two jokers are the highest spades.", 680, 660, "ui", 17, PALE)
        cfg["jokers"] = ui.toggle(1126, 632, cfg["jokers"])


class SpadesSetup(SpadesOptions, RummySetup):
    KEY, TITLE = "spades", "Spades"
    LINE = "Say how many tricks you will take, and take them together with your partner."
    MOST = LEAST = S.PLAYERS

    @property
    def players(self):
        """Clockwise from me: my partner is the third."""
        me = self.app.settings.me[0].strip() or "Player 1"
        return [me, *[n for n in NAMES if n.casefold() != me.casefold()][:S.PLAYERS - 1]]

    def role(self, i):
        return ("you", "computer", PARTNER, "computer")[i]

    def draw_more(self):
        me, left, mate, right = self.players
        self.ui.text(self.ui.fit(f"You and {mate} play against {left} and {right}.", "hand", 19, 470), 92, 530, "hand", 19, INK)

    def table(self, players):
        cfg = self.cfg
        return SpadesTable(self.app, players, cfg["target"], cfg["level"], cfg["jokers"])

    def draw_help(self):
        draw_help(self.app)


def draw_help(app):
    ui, h = app.ui, 150 + 32 * len(HELP)
    y = (H - h) / 2
    ui.box((312, y, 656, h), PAPER, 10)
    ui.text("Spades", 352, y + 44, "handb", 28, INK)
    for i, line in enumerate(HELP):
        ui.text(line, 352, y + 92 + 32 * i, "ui", 18, INK)
    if ui.button((760, y + h - 58, 168, 42), "Back", size=17, ink=True, key=(pygame.K_ESCAPE, pygame.K_RETURN)):
        app.overlay = None


# ---- the table ----------------------------------------------------------------------------
class SpadesTable(CardTable):
    KEY = "spades"
    KEYS = "Arrows choose a card or a bid, Space plays it"
    LAST = "Last hand"
    BIG, MID, HELD, HAND, MIDDLE, OFFSET = BIG, MID, HELD, HAND, MIDDLE, OFFSET

    def __init__(self, app, names, target=500, level="easy", jokers=False, rng=None):
        self.app, self.ui, self.sounds = app, app.ui, app.sounds
        pygame.key.set_repeat()
        self.rng = rng or random.Random()
        self.game = S.Spades(names, target, jokers, self.rng)
        self.level, self.art = ai.LEVELS[level], Art(self.ui)
        self.people, self.bots = [self.ME], True
        self.broken = 0                             # records of the whole game
        self.new_hand()

    @classmethod
    def online(cls, app, wire):
        """The table of the room we are in, from what the server just said about it."""
        t = cls.__new__(cls)
        t.app, t.ui, t.sounds, t.wire, t.ME = app, app.ui, app.sounds, wire, wire.you
        pygame.key.set_repeat()
        t.rng, t.level, t.art, t.broken = random.Random(), ai.LEVELS[wire.rules.level], Art(t.ui), 0
        t.people = [] if wire.watching else [i for i, p in enumerate(wire.players) if not p[1]]     # nothing for my record book if I only watch
        t.bots = any(p[1] for p in wire.players)
        t.game = Seen([p[0] for p in wire.players], wire.rules, None if wire.watching else wire.you)
        t.game.take_in(wire.view, fresh=True)
        t.new_hand()
        if wire.step:                               # it was under way already
            t.age, t.wait, t.news = 9.0, 0, []
            t.place()
            for s in t.sprites.values():
                s.arrive()
            if t.game.phase == S.OVER:
                t.mode = "over"
        return t

    def new_hand(self):
        game = self.game
        self.mode, self.picked, self.number = "play", None, None        # the card and the bid chosen with the keys or a click
        self.news, self.toast = [], None
        self.shown, self.swept = [], []             # the last trick while it is still seen, and cards on their way: [card, player]
        self.sprites = {c: Sprite(*self.middle, self.MID) for c in (*(c for hand in game.hands for c in hand), *(c for _, c in game.trick))}
        self.sort_suits()
        order = [game.hands[(game.dealer + 1 + k) % 4][i] for i in range(S.TRICKS) for k in range(4) if i < len(game.hands[(game.dealer + 1 + k) % 4])]
        for k, card in enumerate(order):
            self.sprites[card].delay = .3 + .035 * k
        self.age, self.wait = 0.0, .3 + .035 * len(order) + .5
        self.tell(f"{self.name(game.dealer)} {'deal' if game.dealer == self.ME else 'deals'}.")

    def sort_suits(self):
        """How my hand is sorted, until the next one: without clubs the spades go between the red suits."""
        clubs = self.ME < 0 or any(S.suit(c) == S.CLUBS for c in self.game.hands[self.ME])
        self.order = (S.SPADES, S.HEARTS, S.CLUBS, S.DIAMONDS) if clubs else (S.HEARTS, S.SPADES, S.DIAMONDS, S.CLUBS)

    # -- little helpers --
    @property
    def middle(self):
        return self.MIDDLE[0] - self.MID / 2, self.MIDDLE[1] - self.MID * TALL / 2

    def place_of(self, p):
        """Where a player sits: 0 is this side of the table, then clockwise."""
        return (p - max(0, self.ME)) % 4

    @property
    def mine(self):
        return (self.game.phase != S.OVER and self.game.current == self.ME and self.wait <= 0 and self.mode == "play"
                and (not self.wire or self.wire.on and self.asked <= 0))

    @property
    def bidding(self):
        return self.mine and self.game.phase == S.BID

    def side_name(self, side):
        two = sorted((side, side + 2), key=lambda p: p != self.ME)
        return " & ".join(self.name(p) for p in two)

    @property
    def sides(self):
        """Ours first."""
        ours = max(0, self.ME) % 2
        return ours, 1 - ours

    # -- moves, by anyone --
    # Each does something in the game and then tells about it. Online the server does the
    # first and tells every device, which then only does the second.
    def act_look(self):
        if self.wire:
            self.ask("look")
        elif self.game.look(self.ME):
            self.sounds.play("pick")

    def act_bid(self, n, blind=False):
        if self.wire:
            self.ask("bid", n=n, blind=blind)
            return True
        who = self.game.current
        if not self.game.bid(n, blind):
            return False
        self.bid_made(who, n, blind)
        return True

    def bid_made(self, who, n, blind):
        game, me = self.game, who == self.ME
        self.number = None
        self.sounds.play("ring" if blind else "tap", .7)
        self.tell(f"{self.name(who)} {'bid' if me else 'bids'} {bid_name(n, blind)}.")
        if n == 0:
            self.say(f"{self.name(who)} {'bid' if me else 'bids'} {bid_name(n, blind)}!", 2)
        self.wait = .8
        if game.phase == S.PLAY:
            self.wait = 1.3
            self.tell(f"{game.contract(0) + game.contract(1)} of 13 tricks are bid.")

    def act_play(self, card):
        if self.wire:
            self.ask("play", card=card)
            return True
        who, broken = self.game.current, self.game.broken
        taker = self.game.play(card)
        if taker is None:
            return False
        self.played(who, card, taker, not broken and self.game.broken)
        return True

    def played(self, who, card, taker, broke):
        """taker: who got the trick with that, or -1. broke: the first spade of the hand."""
        game = self.game
        self.picked = None
        self.sweep()
        self.sounds.clack(.5)
        if broke:
            self.sounds.play("slam", .35)
            self.tell("Spades are broken.")
        self.wait = .7
        if taker < 0:
            return
        self.shown, self.wait = list(game.tricks[-1]), 1.5
        self.tell(f"{self.name(taker)} {'take' if taker == self.ME else 'takes'} the trick.")
        if game.bids[taker] == 0 and game.won[taker] == 1:
            self.say(f"{'Your' if taker == self.ME else game.names[taker] + '’s'} {bid_name(0, game.blind[taker])} is broken!", 2.2)
            self.sounds.play("bust", .6)
        else:
            side = taker % 2
            if game.contract(side) and game.taken(side) == game.contract(side):
                self.say(f"{self.side_name(side)} made {'your' if self.ME in (side, side + 2) else 'their'} bid of {game.contract(side)}.", 1.8)
                self.sounds.play("bank", .6)
        if game.phase == S.OVER:
            self.wait = 2.2
            self.ended()

    def follow(self, event, view):
        """Someone did something. The view says how things stand after it."""
        do, who, game, broken = event["do"], event["who"], self.game, self.game.broken
        was = game.take_in(view, event, do == "next")
        self.asked = 0
        if do == "next":
            self.new_hand()
            return
        for card, before in was.items():            # turned over: it goes on from where it was
            self.sprites[card] = self.sprites.pop(before, None) or Sprite(*self.middle, self.MID)
        for card in (c for hand in game.hands for c in hand):
            self.sprites.setdefault(card, Sprite(*self.middle, self.MID))
        if do == "look":
            if who == self.ME:
                self.sort_suits()
                self.sounds.play("pick")
        elif do == "bid":
            self.bid_made(number(who, S.PLAYERS), number(event["n"], S.TRICKS + 1), event["blind"] is True)
        elif do == "play":
            self.played(number(who, S.PLAYERS), event["card"], number(event["taker"], S.PLAYERS, least=-1), not broken and game.broken)

    def sweep(self):
        """The last trick goes to whoever took it."""
        if self.shown:
            taker = S.best(self.shown)[0]
            self.swept = [(c, taker) for _, c in self.shown]
            self.shown = []

    def ended(self):
        """The hand is over: keep the records."""
        game = self.game
        for side, r in enumerate(game.rounds[-1]):
            for p in (side, side + 2):
                self.record("s_hand", r["score"], p, f"hand {len(game.rounds)}, with {game.names[game.partner(p)]}")
                if game.bids[p] and r["won"] >= r["bid"]:
                    self.record("s_bid", r["bid"], p, f"with {game.names[game.partner(p)]}, {r['won']} taken")
        if game.winner is not None:
            self.score_win()

    def score_win(self):
        game, me = self.game, self.ME
        if me not in game.winners:
            return
        ours, theirs = game.totals[me % 2], game.totals[1 - me % 2]
        rest = f"to {game.target:,}, with {game.names[game.partner(me)]}"
        self.record("s_win", ours, me, rest)
        self.record("s_margin", ours - theirs, me, f"{ours:,} to {theirs:,}")
        self.record("s_close", ours - theirs, me, f"{ours:,} to {theirs:,}")
        self.record("s_quick", len(game.rounds), me, rest)
        if self.bots:
            if not self.wire:                       # online the server notices
                self.app.beat("spades", self.level.name.lower())
            self.record("s_level", list(ai.LEVELS.values()).index(self.level) + 1, me, rest)

    # -- time --
    def think(self):
        """What a computer does now."""
        game, me = self.game, self.game.current
        if game.phase == S.BID:
            if game.may_blind(me):
                if ai.blind(game, self.level, self.rng):
                    self.act_bid(0, True)
                    return
                game.look(me)
            self.act_bid(ai.choose_bid(game, self.rng, self.level))
        else:
            self.act_play(ai.choose(game, self.rng, self.level))

    def update(self, dt):
        if self.wire:
            self.asked = max(0, self.asked - dt)
            self.listen()
            if self.app.scene is not self:
                return
        if not self.age:                            # not before: the players may still be introduced
            self.sounds.play("whoosh", .4)
        was, self.age = self.age, self.age + dt
        if self.news and len(self.news) == 1 and was < 2 and int(was / .14) != int(self.age / .14) and self.wait > .5:
            self.sounds.play("pick", .35)           # the cards are dealt
        self.place()
        for s in self.sprites.values():
            s.update(dt)
        self.swept = [t for t in self.swept if self.sprites[t[0]].moving]
        if self.toast:
            self.toast[1] -= dt
            if self.toast[1] <= 0:
                self.toast = None
        if self.mode != "play":
            return
        self.wait -= dt
        if self.shown and self.wait <= SWEEP:
            self.sweep()
        if self.wait > 0:
            return
        game = self.game
        if game.phase == S.OVER:
            self.mode = "over"
            if game.winner is None:                 # the podium has sounds of its own
                self.sounds.play("bank")
        elif game.current != self.ME:
            if not self.wire:
                self.think()
        elif self.mine and game.phase == S.PLAY and len(game.hands[self.ME]) == 1:
            self.act_play(game.hands[self.ME][0])   # nothing to choose any more

    # -- where everything goes --
    def plates(self):
        """player -> where their name and cards are; mine is above my hand."""
        return {p: (*PLATES[self.place_of(p)], PLATE[0], PLATE[1] if self.place_of(p) or self.ME < 0 else 76) for p in range(4)}

    def emote_at(self, p):
        x, y, w, h = self.plates()[p]
        return x + w / 2, y + h / 2

    def sorted_hand(self):
        """Red and black take turns; high cards first."""
        if self.ME < 0:
            return []
        hand = self.game.hands[self.ME]
        if not self.seen:
            return list(hand)
        return sorted(hand, key=lambda c: (self.order.index(S.suit(c)), -S.height(c)))

    @property
    def seen(self):
        """Whether I have looked at my cards."""
        return self.ME >= 0 and self.game.looked[self.ME]

    def hand_spots(self):
        """[(card, x, y)]"""
        cards, (x, y, w) = self.sorted_hand(), self.HAND
        step = min(self.BIG + 6, (w - self.BIG) / max(1, len(cards) - 1))
        x0 = x + (w - self.BIG - step * (len(cards) - 1)) / 2
        return [(c, x0 + step * i, y - (18 if c == self.picked else 0)) for i, c in enumerate(cards)]

    def held_spots(self, p, n, r):
        """Where n cards of another player lie, face down on their plate."""
        step = min(15, (r[2] - 24 - self.HELD) / max(1, n - 1))
        x0 = r[0] + (r[2] - self.HELD - step * (n - 1)) / 2
        return [(x0 + step * i, r[1] + 54) for i in range(n)]

    def place(self):
        """Give every card its goal. Returns them in the order they are painted."""
        game, order, backs, plates = self.game, [], self.backs, self.plates()

        def put(card, x, y, w, face, back):
            s = self.sprites[card]
            s.goal = x, y, w, face
            if s.back is None or s.face > .5 or not s.moving:
                s.back = back
            order.append(card)
        for p, hand in enumerate(game.hands):
            if p != self.ME:
                for card, (x, y) in zip(hand, self.held_spots(p, len(hand), plates[p])):
                    put(card, x, y, self.HELD, 0, backs[p])
        for card, x, y in self.hand_spots():
            put(card, x, y, self.BIG, int(self.seen), backs[self.ME])
        x, y = self.middle
        for p, card in self.shown or game.trick:
            dx, dy = self.OFFSET[self.place_of(p)]
            put(card, x + dx, y + dy, self.MID, 1, backs[p])
        for card, p in self.swept:
            r = plates[p]
            put(card, r[0] + r[2] / 2 - 12, r[1] + r[3] / 2 - 17, 24, 0, backs[game.dealer])
        return order

    @staticmethod
    def face_of(card, sprite):
        return None if sprite.face <= .5 else card if card < CARDS else sprite.card

    # -- painting --
    def backdrop(self):
        app = self.app
        if "spades" not in app._backdrops:
            ui, real = self.ui, self.ui.screen
            page = app.wood_page()
            ui.screen = page
            app.tray(TRAY, FELT)
            app.paper(PAD)
            ui.screen = real
            app._backdrops["spades"] = page
        return app._backdrops["spades"]

    def note(self, p):
        """What to say next to a name."""
        game = self.game
        if self.wire and p != self.ME and not self.wire.players[p][4] and not self.wire.players[p][1]:
            return "away"
        return "dealer" if p == game.dealer else "partner" if self.ME >= 0 and p == game.partner(self.ME) else ""

    def bid_line(self, p):
        game = self.game
        if game.bids[p] is None:
            return "bidding…" if p == game.current and self.wait <= 0 else "no bid yet"
        return f"bid {bid_name(game.bids[p], game.blind[p])}" + (f" · won {game.won[p]}" if game.phase != S.BID else "")

    def draw(self):
        ui, game = self.ui, self.game
        ui.screen.blit(self.backdrop(), (0, 0))
        for p, r in self.plates().items():
            now = p == game.current and game.phase != S.OVER and not self.shown
            ui.box(r, FELT_DARK, 10, BRASS if now else (12, 46, 45), 2, 200)
            note = self.note(p)
            ui.text(ui.fit(self.name(p), "bold", 17, r[2] - 90), r[0] + 12, r[1] + 16, "bold", 17, BRASS if now else CREAM)
            ui.text(note, r[0] + r[2] - 12, r[1] + 17, "ui", 14, PALE, "midright")
            failed = game.bids[p] == 0 and game.won[p]
            ui.text(self.bid_line(p), r[0] + 12, r[1] + 39, "ui", 16, (240, 140, 120) if failed else PALE)
            if p == self.ME:
                self.draw_tricks(p, r[0] + 14, r[1] + 61)
        self.draw_cards()
        self.draw_pad()
        self.draw_controls()

    def draw_tricks(self, p, x, y):
        """A dot for every trick that was bid, filled once it is won; bags are red."""
        game, bid = self.game, self.game.bids[p]
        for k in range(max(bid or 0, game.won[p])):
            color = BRASS if k < (bid or 0) else (206, 78, 62)
            self.ui.box((x + 16 * k, y - 5, 11, 11), color if k < game.won[p] else FELT_DARK, 5, color, 2)

    def draw_cards(self):
        ui, game = self.ui, self.game
        order, moving = self.place(), []
        legal = set(game.legal()) if self.mine and game.phase == S.PLAY else None
        mine = set(game.hands[self.ME]) if self.ME >= 0 else set()
        over = self.under_mouse() if legal else None
        winning = S.best(self.shown or game.trick)[1] if self.shown or game.trick else None
        for card in order:
            s = self.sprites[card]
            if s.moving:
                moving.append(card)
                continue
            self.paint_card(card, BRASS if card == winning or legal and card in legal and card in (over, self.picked) else None)
            if legal is not None and card in mine and card not in legal:
                ui.box((s.x, s.y, s.w, s.w * TALL), (20, 16, 14), 8, alpha=120)
        for card in moving:                         # on top of everything else
            self.paint_card(card)

    def under_mouse(self):
        """The card of my hand under the mouse."""
        for card, x, y in reversed(self.hand_spots()):
            if self.ui.over((x, y, self.BIG, self.BIG * TALL)):
                return card
        return None

    def draw_pad(self):
        ui, game = self.ui, self.game
        x, y, w, h = PAD
        ui.text("Spades", x + 18, y + 38, "handb", 25, INK)
        ui.text(f"to {game.target:,}" + (", jokers" if game.jokers else ""), x + w - 18, y + 41, "hand", 16, FADED, "midright")
        for i, side in enumerate(self.sides):
            cy, ours = y + 80 + 62 * i, self.ME >= 0 and i == 0
            font = "handb" if ours else "hand"
            ui.text(ui.fit(self.side_name(side), font, 18, 180), x + 18, cy, font, 18, INK)
            ui.text(f"{game.totals[side]:,}", x + w - 18, cy, "handb", 20, RED if game.totals[side] < 0 else INK, "midright")
            said = [game.bids[p] for p in (side, side + 2) if game.bids[p] is not None]
            text = f"bid {game.contract(side)}" + ("" if len(said) == 2 else " so far") + (f", won {game.taken(side)}" if game.phase != S.BID else "") if said else "no bid yet"
            ui.text(text, x + 18, cy + 24, "ui", 15, FADED)
            ui.text(f"{game.bags[side]} bag{'' if game.bags[side] == 1 else 's'}", x + w - 18, cy + 24, "ui", 15, RED if game.bags[side] > 7 else FADED, "midright")
            ui.line(x + 18, cy + 41, x + w - 18, cy + 41, PAPER_LINE)
        top, col = y + 80 + 62 * 2 + 4, (w - 30) / 2
        ui.text("Hands", x + 18, top + 4, "ui", 14, FADED)
        rows = int((y + h - top - 24) // 23)
        for k, hand in enumerate(game.rounds[-rows:]):
            for i, side in enumerate(self.sides):
                r = hand[side]
                right = x + 15 + col * (i + 1) - 4
                ui.text(f"{r['won']} of {r['bid']}", right - 62, top + 28 + 23 * k, "ui", 14, FADED, "midright")
                ui.text(f"{r['score']:+d}", right, top + 28 + 23 * k, "hand", 16, RED if r["score"] < 0 else INK, "midright")

    def hint(self):
        game, who = self.game, self.game.current
        if game.phase == S.OVER or self.age < 1.5 and not any(b is not None for b in game.bids):
            return "" if game.phase == S.OVER else "Dealing…"
        if self.shown:
            return ""
        if who != self.ME:
            away = self.wire and not self.wire.players[who][4] and not self.wire.players[who][1]
            return f"{game.names[who]} is {'away' if away else 'bidding' if game.phase == S.BID else 'playing'}…"
        if game.phase == S.BID:
            return "Your bid comes before your cards, if you dare." if game.may_blind(who) else "Your bid: how many tricks will you take?"
        if game.trick:
            led = S.suit(game.trick[0][1])
            return (f"Your turn: follow with one of your {S.R.SUITS[led]}." if any(S.suit(c) == led for c in game.hands[who])
                    else f"You have no {S.R.SUITS[led]}: play any card.")
        return "You lead: any card." if game.broken else "You lead: anything but spades, until they are broken."

    def draw_controls(self):
        ui = self.ui
        if self.toast:
            text = ui.fit(self.toast[0], "bold", 20, 760)
            w = ui.width(text, "bold", 20) + 50
            ui.box((492 - w / 2, 442, w, 46), BRASS, 23, (122, 84, 34), 2)
            ui.text(text, 492, 464, "bold", 20, DARK, "center")
        ui.text(self.hint(), 32, 634, "bold", 18, BRASS if self.mine else SOFT)
        for i, line in enumerate(self.news):
            ui.text(ui.fit(line, "ui", 15, 282), 982, 634 + 24 * i, "ui", 15, SOFT, alpha=110 + 145 * (i + 1) // len(self.news))
        if self.mode != "play":
            return
        if self.bidding:
            if self.draw_bids():
                return
        elif self.ME < 0:
            if ui.button((980, 502, 282, 50), "Stop watching", primary=True, size=20):
                self.quit_game()
                return
        elif ui.button((980, 502, 282, 50), "Play it", self.mine and self.picked is not None, True, 20, (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER)):
            self.act_play(self.picked)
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

    def draw_bids(self):
        """Choosing my bid, in the middle of the table. True if something was done."""
        ui, game, me = self.ui, self.game, self.ME
        mate = game.bids[game.partner(me)]
        if game.may_blind(me):
            behind = game.totals[1 - me % 2] - game.totals[me % 2]
            ui.box((290, 176, 404, 196), PAPER, 12)
            ui.text(f"You are {behind} behind", 492, 210, "handb", 25, INK, "center")
            ui.text("Blind nil: 200 for taking no trick, or 200 off.", 492, 246, "ui", 16, INK, "center")
            ui.text(f"{game.names[game.partner(me)]} bid {bid_name(mate)}." if mate is not None else "Bid it now, or look at your cards first.",
                    492, 272, "ui", 16, FADED, "center")
            if ui.button((304, 302, 182, 50), "Bid blind nil", ink=True, size=18):
                self.act_bid(0, True)
                return True
            if ui.button((498, 302, 182, 50), "Look at my cards", primary=True, size=18, key=(pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER)):
                self.act_look()
                return True
            return False
        step = 54
        ui.box((290, 166, 404, 232), PAPER, 12)
        ui.text("Your bid", 310, 196, "handb", 25, INK)
        ui.text(f"{game.names[game.partner(me)]} bid {bid_name(mate, game.blind[game.partner(me)])}" if mate is not None else "Your partner bids later",
                678, 198, "ui", 16, FADED, "midright")
        for n in range(S.TRICKS + 1):
            r = (306 + step * (n % 7), 222 + 54 * (n // 7), step - 6, 46)
            if ui.button(r, "Nil" if n == 0 else f"{n}", primary=self.number == n, ink=self.number != n, size=18):
                self.number = n
        for n in range(10):
            if ui.take((pygame.K_0 + n, pygame.K_KP0 + n)):
                self.number = n
        move = ui.take((pygame.K_RIGHT, pygame.K_UP)) - ui.take((pygame.K_LEFT, pygame.K_DOWN))
        if move:
            self.number = max(0, min(S.TRICKS, -1 + move + 1 if self.number is None else self.number + move))
        text = "Choose how many tricks" if self.number is None else "Nil: take no trick, for 100" if self.number == 0 else f"Bid {self.number}"
        if ui.button((306, 336, 372, 48), text, self.number is not None, True, 19, (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER)):
            self.act_bid(self.number)
            return True
        return False

    def touch(self):
        """Playing a card: a click does it, or the arrows and Space."""
        ui, game = self.ui, self.game
        if not self.mine or game.phase != S.PLAY:
            self.picked = None
            return
        legal = game.legal()
        hand = [c for c in self.sorted_hand() if c in legal]
        move = ui.take((pygame.K_RIGHT,)) - ui.take((pygame.K_LEFT,))
        if move:
            at = hand.index(self.picked) + move if self.picked in hand else 0 if move > 0 else -1
            self.picked = hand[at % len(hand)]
            self.sounds.play("pick", .5)
        card = self.under_mouse()
        if card is None:
            return
        ui.hot = card in legal
        if ui.click:
            ui.click = None
            if card in legal:
                self.act_play(card)
            else:
                self.say(self.why_not(), 1.8)

    def why_not(self):
        """Why a card of mine may not be played."""
        game = self.game
        return f"You have to follow with {S.R.SUITS[S.suit(game.trick[0][1])]}." if game.trick else "Spades have not been broken yet."

    # -- the show, and after a hand --
    @property
    def entries(self):
        found = super().entries
        if self.ME >= 0:
            mate = self.game.partner(self.ME)
            found[mate] = found[mate]._replace(note=", ".join(w for w in (found[mate].note, PARTNER) if w))
        return found

    def versus(self):
        game = self.game
        computers = f" · {self.level.name.lower()} computers" if self.bots else ""
        return Versus(self.app, self.entries, "Spades", f"Partners to {game.target:,}{' · jokers' if game.jokers else ''}{computers}", "Place your bids!")

    @property
    def title(self):
        game = self.game
        if game.winner is None:
            return f"Hand {len(game.rounds)}"
        if self.ME in game.winners:
            return f"You and {game.names[game.partner(self.ME)]} win!"
        return " and ".join(game.names[p] for p in game.winners) + " win!"

    @property
    def podium(self):
        game = self.game
        if self.mode != "over" or game.winner is None or self.details:
            return None
        if self.stage is None:
            entries = [e._replace(name=self.name(i), score=f"{game.totals[i % 2]:,}") for i, e in enumerate(self.entries)]
            self.stage = Podium(self.app, ranked(entries, [(i in game.winners, game.totals[i % 2]) for i in range(4)]), self.title, not self.app.SHOW)
        return self.stage

    @property
    def praise(self):
        return f"{self.broken} new record{'s' if self.broken > 1 else ''} in this game" if self.broken else ""

    def result_rows(self, side):
        """[(what, points)] of the last hand, for one side."""
        game, r = self.game, self.game.rounds[-1][side]
        made = r["won"] >= r["bid"]
        rows = [(f"Bid {r['bid']}, won {r['won']}", 10 * r["bid"] if made else -10 * r["bid"])]
        if r["bags"]:
            rows.append((f"{r['bags']} bag{'' if r['bags'] == 1 else 's'}", r["bags"]))
        rows += [(f"{self.name(p)}: {bid_name(0, game.blind[p])} {'made' if n > 0 else 'failed'}", n) for p, n in r["nils"]]
        if r["fine"]:
            rows.append(("Ten bags", -r["fine"]))
        return rows

    def draw_result(self, dt):
        if self.podium:
            self.draw_podium(dt)
            return
        ui, game = self.ui, self.game
        rows = [self.result_rows(side) for side in self.sides]
        h = 330 + 32 * max(map(len, rows))
        x, y = 172, (H - h) / 2
        ui.shade(90)
        ui.box((x, y, 640, h), PAPER, 12)
        ui.text(self.title, x + 320, y + 46, "display", 38, INK, "center")
        bottom = y + 142 + 32 * max(map(len, rows))
        for i, side in enumerate(self.sides):
            left, right, r = x + 30 + 300 * i, x + 310 + 300 * i, game.rounds[-1][side]
            if game.winner == side:
                ui.box((left - 8, y + 80, 296, bottom - y + 2), (250, 218, 140), 8)
            ui.text(ui.fit(self.side_name(side), "handb", 21, 270), left, y + 102, "handb", 21, INK)
            for k, (what, n) in enumerate(rows[i]):
                ui.text(ui.fit(what, "hand", 18, 210), left, y + 142 + 32 * k, "hand", 18, INK)
                ui.text(f"{n:+d}" if n else "0", right, y + 142 + 32 * k, "hand", 19, RED if n < 0 else INK, "midright")
            ui.line(left, bottom - 10, right, bottom - 10, INK, 2)
            ui.text("This hand", left, bottom + 12, "hand", 18, INK)
            ui.text(f"{r['score']:+d}", right, bottom + 12, "handb", 21, RED if r["score"] < 0 else INK, "midright")
            ui.text("Total", left, bottom + 42, "handb", 20, INK)
            ui.text(f"{game.totals[side]:,}", right, bottom + 42, "handb", 23, RED if game.totals[side] < 0 else INK, "midright")
            ui.text(f"{game.bags[side]} of 10 bags", left, bottom + 68, "ui", 15, FADED)
        if game.winner is None and max(game.totals) >= game.target:
            ui.text("A tie at the top: another hand decides.", x + 320, y + h - 92, "bold", 17, RED, "center")
        elif self.broken:
            ui.text(self.praise, x + 320, y + h - 92, "handb", 18, RED, "center")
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
        self.app.scene = type(self)(self.app, g.names, g.target, self.level.name.lower(), g.jokers)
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
            self.app.go_spades()
