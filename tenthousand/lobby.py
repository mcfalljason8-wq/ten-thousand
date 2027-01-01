"""Screens for playing online: signing in, the lobby that is always open, a game being set up."""
import time

import pygame

from . import ai, dice3d, net
from . import domino_table, holdem_match, holdem_table, home, spades_table
from .holdem_table import HoldemOptions
from .rummy_table import RummyOptions, about, draw_help, rules_of
from .ui import BRASS, CREAM, FADED, INK, PAPER_LINE, SOFT

PALE = (158, 196, 188)
RULE = (44, 112, 106)
ENTER = (pygame.K_RETURN, pygame.K_KP_ENTER)
IVORY = net.IVORY, net.PIP
STATES = {"lobby": "in the lobby", "waiting": "setting up a game", "playing": "playing", "watching": "watching a game", "away": "away"}
CHOICES = (("dice", "10,000", "Six dice. Push your luck."), ("rummy", "Rummy", "Lay down runs, and play off of everyone’s."),
           ("holdem", "Texas Hold ’Em", "Two cards, five to share. Casual, or pro with your purse."),
           ("domino", "Dominoes", "Match the ends, and count the fives."),
           ("spades", "Spades", "Two against two: bid, and take what you bid."))


class Lobby(RummyOptions):
    POKER, BONES, TRICKS = HoldemOptions, domino_table.DominoOptions, spades_table.SpadesOptions
    guest = None                        # who to invite to the game that is being chosen

    def __init__(self, app, note=""):
        self.app, self.ui = app, app.ui
        self.note = note
        self.focus = None
        self.draft = ""                 # what is being typed into the chat
        self.password = self.other = "" # as typed; never saved
        self.show = False               # the password in plain view
        self.view = ""                  # "account", or "people" while inviting from a room
        self.pages = {}                 # which part of a long list is on screen
        pygame.key.set_repeat(400, 40)
        cfg = app.settings
        self.new = not cfg.user         # making an account rather than signing in
        if not cfg.user and not self.me[0].startswith("Player "):
            cfg.user = self.me[0].strip()
        if cfg.token and not app.line and not note:
            app.go_online()
        if app.line:
            app.line.look(*cfg.look)

    @property
    def wire(self):
        return self.app.line

    @property
    def me(self):
        return self.app.settings.me

    @property
    def rules(self):
        return self.wire.rules if self.wire and self.wire.room else self.app.settings.rules

    @property
    def where(self):
        """Which screen to show."""
        wire = self.wire
        if not self.app.settings.token and not (wire and wire.token):
            return "door"
        if not wire:
            return "off"
        if wire.room is not None:
            return "room"
        return self.view if self.view in ("account", "new") else "hall"

    # -- what the buttons do ------------------------------------------------------
    @property
    def ready(self):
        """Whether everything needed to come in has been filled in."""
        cfg = self.app.settings
        return bool(cfg.server.strip() and cfg.user.strip() and self.password
                    and (cfg.code.strip() or not self.new) and not self.wire)

    def sign_in(self):
        cfg = self.app.settings
        cfg.save()
        self.note, self.focus = "", None
        self.app.go_online(self.password, cfg.code if self.new else None)

    def connect(self):
        self.note = ""
        self.app.go_online()

    def sign_out(self):
        self.view, self.note, self.new = "", "", False
        if self.wire:
            self.app.sign_out()
        else:
            self.app.settings.token = ""
            self.app.settings.save()

    def change_password(self):
        self.wire.say(t="password", old=self.password, new=self.other)

    def back(self):
        """To the first screen, still online."""
        self.app.go_home()

    @property
    def chosen(self):
        """(rules, game) for a new game."""
        cfg = self.app.settings
        game = self.game
        return (rules_of(cfg.rummy) if game == "rummy" else holdem_table.rules_of(cfg.holdem) if game == "holdem"
                else domino_table.rules_of(cfg) if game == "domino" else spades_table.rules_of(cfg.spades) if game == "spades" else cfg.rules), game

    @property
    def games(self):
        """Those of CHOICES that the server and this device know, without any that the server still keeps closed."""
        return [c for c in CHOICES if c[0] in self.wire.games and (home.TRIAL or not self.ui.skins.soon(c[0]))]

    @property
    def game(self):
        """The one that is chosen, if it can be played."""
        return self.app.settings.game if self.app.settings.game in [c[0] for c in self.games] else "dice"

    def new_game(self):
        """Open a game, for the guest if there is one."""
        self.app.settings.save()
        if self.guest:
            self.wire.invite(self.guest, *self.chosen)
        else:
            self.wire.create(*self.chosen)
        self.view, self.guest = "", None

    def choose_game(self, guest=None):
        """Which game is it to be? An older server only knows one."""
        self.guest = guest
        if len(self.games) > 1:
            self.view, self.typed = "new", None
        else:
            self.new_game()

    def invite(self, name):
        if self.wire.room is None:
            self.choose_game(name)
        else:
            self.wire.invite(name, self.wire.rules, self.wire.game)

    @property
    def draw_help(self):
        """The rules of the card games, in a room for one."""
        game = self.wire and self.wire.room is not None and self.wire.game
        found = {"rummy": draw_help, "holdem": holdem_table.draw_help, "domino": domino_table.draw_help, "spades": spades_table.draw_help}.get(game)
        return (lambda: found(self.app)) if found else None

    def add_computer(self):
        """The computer players of the setup screen lend their dice."""
        paints = [(p[2], p[3]) for p in self.app.settings.players if p[1]] or [IVORY]
        body, pips = paints[sum(p[1] for p in self.wire.players) % len(paints)]
        self.wire.say(t="computer", body=body, pips=pips)

    def send(self):
        self.wire.talk(self.draft)
        self.draft = ""

    def update(self, dt):
        wire = self.wire
        if not wire:
            return
        wire.poll()
        self.app.remember()
        if self.where in ("hall", "room"):
            wire.read(self.where == "hall")     # that chat is in full view
        why = wire.ended
        try:
            while wire.stream and not why:
                msg = wire.stream.popleft()
                wire.take(msg)
                if msg["t"] == "start":
                    self.app.go_table(wire)
                    return
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            why = "The server sent something this version does not understand."
        if why:
            self.note, self.view = why, ""
            self.app.hang_up()
            return
        if wire.on and self.view != "account" or wire.changed:
            self.password = self.other = ""
            self.show = False
        if wire.changed:
            self.view = ""
        wire.changed = None
        if wire.room is None and self.view == "people" or wire.room is not None and self.view == "new":
            self.view = ""

    # -- words both versions of the screens use ----------------------------------------
    @property
    def message(self):
        """What to tell the player at the bottom of the screen."""
        wire = self.wire
        if not wire:
            return self.note
        if not wire.on:
            return ("Connection lost. Trying again…" if wire.been_on
                    else f"{wire.trouble} Trying again…" if wire.trouble else "Connecting…")
        return wire.note

    @staticmethod
    def room_lines(room):
        """(who, state, button) for a line in the list of games."""
        n = len(room["names"])
        state = ("your seat is waiting" if room["mine"] else "game under way" if room["playing"]
                 else f"{n} player{'s' if n != 1 else ''}, waiting for more" if room["open"] else "full")
        if room["game"] != "dice":
            state = f"{net.GAMES.get(room['game'], 'another game')}{' pro' if room.get('pro') else ''}, {state}"
        return ", ".join(room["names"]), state, "Go back" if room["mine"] else "Join"

    @property
    def others(self):
        """Who is online and not in the game we are setting up."""
        here = {p[0] for p in self.wire.players if p[4]}
        order = list(STATES)
        return sorted((p for p in self.wire.people if p["name"] not in here),
                      key=lambda p: (order.index(p["state"]) if p["state"] in order else 9, p["name"].casefold()))

    def invite_button(self, person):
        """(label, enabled)"""
        wire = self.wire
        asked = time.monotonic() - wire.asked.get(person["name"], -99) < 10
        return ("Asked" if asked else "Invite",
                wire.on and not asked and person["state"] != "playing" and not (wire.room is not None and wire.full))

    def page(self, name, items, n):
        """The part of a list that fits, and whether there is more."""
        parts = max(1, -(-len(items) // n))
        k = self.pages.get(name, 0) % parts
        return items[k * n:(k + 1) * n], parts > 1

    def turn(self, name):
        self.pages[name] = self.pages.get(name, 0) + 1

    def seat_note(self, i):
        wire = self.wire
        _, cpu, _, _, here = wire.players[i]
        return ("computer" if cpu else "away" if not here else "you" if i == wire.you
                else "runs the game" if i == wire.owner else "")

    # -- drawing -------------------------------------------------------------------
    def draw(self):
        ui = self.ui
        ui.screen.blit(self.app.backdrop("setup"), (0, 0))
        ui.text("Play online", 58, 74, "display", 56, CREAM)
        where = self.where
        ui.text(f"{net.GAMES[self.wire.game]}{':' * (self.wire.game == 'domino')} {self.about}" if where == "room" else f"The lobby is always open. You are signed in as {self.app.settings.user}." if where != "door"
                else "Everyone plays at the same table, on PCs and phones, wherever they are.", 62, 128, "ui", 19, SOFT)
        getattr(self, f"draw_{where}")()
        if self.app.scene is self and self.message and self.where == where:
            right, room = (1222, 730) if where in ("door", "off", "account", "new") else (960, 560)
            size = 18
            while size > 14 and ui.width(self.message, "bold", size) > room:
                size -= 1
            ui.text(ui.fit(self.message, "bold", size, room), right, 746, "bold", size, BRASS, "midright")

    def draw_levels(self, x, y, w, h, gap, size):
        """How well the computers play, in 10,000."""
        cfg = self.app.settings
        for k, level in enumerate(ai.STYLES):
            if self.ui.button((x + (w + gap) * k, y, w, h), level.title(), primary=cfg.rules.level == level, size=size):
                cfg.set_rule(level=level)

    @property
    def about(self):
        """The rules of the game in this room, in a few words."""
        wire = self.wire
        if wire.game == "rummy":
            return about(wire.rules)
        if wire.game == "holdem":
            return holdem_match.about(wire.rules)
        if wire.game == "domino":
            return domino_table.about_rules(wire.rules)
        if wire.game == "spades":
            return spades_table.about_rules(wire.rules)
        return ("with house rules" if wire.rules.house else "with the usual rules") + f", {wire.rules.level} computers"

    def draw_new(self):
        ui, cfg = self.ui, self.app.settings
        ui.text(ui.fit(f"New game with {self.guest}" if self.guest else "New game", "handb", 28, 470), 92, 212, "handb", 28, INK)
        ui.text("What would you like to play?", 92, 262, "ui", 19, INK)
        chosen, options = self.game, None
        few = len(self.games) < 5
        for k, (game, title, line) in enumerate(self.games):
            y = 290 + (96 if few else 79) * k
            if ui.button((92, y, 476, 54 if few else 46), title, primary=chosen == game, ink=chosen != game, size=23):
                cfg.game = game
            ui.text(line, 330, y + (72 if few else 60), "ui", 16, FADED, "center")
        if chosen == "rummy":
            self.draw_options()
        elif chosen == "holdem":
            options = self.poker
            options.draw_options()
        elif chosen == "domino":
            options = self.bones
            options.draw_options()
        elif chosen == "spades":
            options = self.tricks
            options.draw_options()
        else:
            ui.text("House rules", 680, 214, "display", 26)
            ui.line(680, 246, 1180, 246, RULE, 2)
            ui.text("On, as you set them under 10,000." if cfg.rules.house else "Off. You can turn them on under 10,000, on the home screen.",
                    680, 280, "ui", 18, PALE)
            ui.text("Computer players", 680, 350, "display", 26)
            ui.line(680, 376, 1180, 376, RULE, 2)
            self.draw_levels(680, 394, 158, 46, 11, 18)
            ui.text(ai.STYLES[cfg.rules.level], 680, 466, "ui", 17, PALE)
        ready = self.typed is None and (not options or options.affordable and options.typed is None)
        if ui.button((982, 716, 240, 60), "Invite and open" if self.guest else "Open game", self.wire.on and ready, True, 21):
            self.new_game()
        elif ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.view, self.guest = "", None

    @property
    def poker(self):
        """The choices for a table of Hold 'Em."""
        options = self.POKER()
        options.app, options.ui = self.app, self.ui
        return options

    _bones = None

    @property
    def bones(self):
        """The choices for a game of Dominoes."""
        self._bones = self._bones or self.BONES()       # kept: a target may be half typed
        self._bones.app, self._bones.ui = self.app, self.ui
        return self._bones

    _tricks = None

    @property
    def tricks(self):
        """The choices for a game of Spades."""
        self._tricks = self._tricks or self.TRICKS()
        self._tricks.app, self._tricks.ui = self.app, self.ui
        return self._tricks

    @property
    def enough(self):
        """Whether the game could start. Spades finds computers for the empty seats."""
        return len(self.wire.players) > (self.wire.game != "spades")

    @property
    def sides(self):
        """[name and name] of those who will play together, or nothing."""
        wire = self.wire
        if wire.game == "spades":
            names = [*(p[0] for p in wire.players), *["a computer"] * 3][:4]
            if wire.order:                          # an older server goes by the seats
                names = [wire.players[i][0] if i >= 0 else "a computer" for i in wire.order]
            return [" and ".join(names[k::2]) for k in (0, 1)]
        if wire.game != "domino" or not wire.rules.partners or len(wire.players) != 4:
            return []
        names = [p[0] for p in wire.players]
        return [f"{names[k]} and {names[k + 2]}" for k in (0, 1)]

    @property
    def can_swap(self):
        """Whether I may change who plays with whom."""
        wire = self.wire
        return wire.runs and (wire.full or bool(wire.order) and len(wire.players) > 1)

    def draw_face(self, x, y, name, body, pips):
        """What stands next to a name."""
        self.ui.face(x, y, 40, self.wire.looks.get(name, (body, pips, "")))

    @property
    def can_choose(self):
        """Whether I have avatars to choose from."""
        return bool(self.app.settings.show) and "hall" in self.wire.can

    def choose_face(self):
        cfg = self.app.settings
        cfg.next_face()
        cfg.save()
        self.wire.look(*cfg.look)

    def boxes(self, fields, busy=False):
        """Text boxes, one of which has the keyboard. fields: (name, label, x, y, w, text, limit, hint, put)"""
        ui, clicked = self.ui, None
        names = [f[0] for f in fields]
        if self.focus and self.focus not in names:
            self.focus = None
        if not busy and ui.take((pygame.K_TAB,)):
            self.focus = names[(names.index(self.focus) + 1) % len(names)] if self.focus else names[0]
        for name, label, x, y, w, text, limit, hint, put in fields:
            paper = x < 600
            ui.text(label, x, y, "bold", 18, INK if paper else CREAM)
            if self.focus == name and not busy:
                new = ui.typing(text, limit)
                if new != text:
                    put(new)
                    text = new
            secret = name in ("password", "other")
            if secret and ui.button((x + w - 70, y + 19, 70, 46), "Hide" if self.show else "Show", size=16, ink=True):
                self.show = not self.show
            shown = "•" * len(text) if secret and not self.show else text
            if ui.field((x, y + 18, w - 80 * secret, 48), shown, self.focus == name, hint):
                clicked = name
        if clicked or ui.click:
            self.focus = clicked

    def setter(self, thing, name):
        return lambda text: setattr(thing, name, text)

    def draw_door(self):
        ui, cfg = self.ui, self.app.settings
        busy = self.wire is not None
        for x, label, new in ((92, "I have an account", False), (336, "I am new here", True)):
            if ui.button((x, 194, 232, 46), label, not busy, self.new == new, 18, ink=self.new != new):
                self.new, self.note = new, ""
        fields = [("user", "Name", 92, 272, 476, cfg.user, 12, "what the others see", self.setter(cfg, "user")),
                  ("password", "Password", 92, 362, 476, self.password, 100,
                   "at least 8 characters" if self.new else "", self.setter(self, "password"))]
        if self.new:
            fields.append(("code", "Family code", 92, 452, 476, cfg.code, 100, "only needed this once", self.setter(cfg, "code")))
        fields.append(("server", "Address", 680, 284, 500, cfg.server, 100, "game.example.com", self.setter(cfg, "server")))
        self.boxes(fields, busy)
        if self.new:
            ui.text("Use a password that you use nowhere else.", 92, 540, "ui", 17, INK)
        ui.text("Your server", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        for i, line in enumerate(("Whoever runs the server can tell you its address and, to",
                                  "make an account, the family code. This PC then stays",
                                  "signed in. It does not keep your password.")):
            ui.text(line, 680, 384 + 26 * i, "ui", 17, PALE)
        if net.in_the_open(cfg.server):
            ui.text("Not encrypted: use this address at home only.", 680, 484, "bold", 17, BRASS)
        if ui.button((92, 576, 220, 54), "Make account" if self.new else "Sign in", self.ready, True, 20, ENTER):
            self.sign_in()
        elif ui.button((58, 722, 160, 50), "Cancel" if busy else "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.app.hang_up() if busy else self.back()

    def draw_off(self):
        ui = self.ui
        ui.text("Not connected", 92, 212, "handb", 28, INK)
        for i, line in enumerate(ui.wrap(self.note or "You are not connected to the server.", "ui", 18, 470)):
            ui.text(line, 92, 264 + 27 * i, "ui", 18, INK)
        if ui.button((92, 400, 220, 54), "Connect", True, True, 20, ENTER):
            self.connect()
        elif ui.button((324, 400, 160, 54), "Sign out", size=18, ink=True):
            self.sign_out()
        elif ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.back()

    def draw_account(self):
        ui, cfg = self.ui, self.app.settings
        ui.text("Change your password", 92, 212, "handb", 26, INK)
        self.boxes([("password", "Current password", 92, 272, 476, self.password, 100, "", self.setter(self, "password")),
                    ("other", "New password", 92, 362, 476, self.other, 100, "at least 8 characters", self.setter(self, "other"))])
        for i, line in enumerate(("Your other devices will have to sign in again.",
                                  "Forgot it? Whoever runs the server can give you a new one.")):
            ui.text(line, 92, 452 + 25 * i, "ui", 17, INK)
        if self.can_choose:
            ui.text("Next to your name", 680, 494, "display", 26)
            ui.line(680, 520, 1180, 520, RULE, 2)
            ui.face(712, 572, 64, self.my_look)
            if ui.button((766, 547, 260, 50), f"Avatar: {cfg.face_name}", size=18):
                self.choose_face()
        ui.text("This PC", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        ui.text(f"Signed in as {cfg.user}", 680, 284, "bold", 18)
        ui.text(ui.fit(cfg.server, "ui", 17, 500), 680, 312, "ui", 17, PALE)
        ui.text("It stays signed in until you sign out here.", 680, 339, "ui", 17, PALE)
        if ui.button((92, 510, 240, 54), "Change password", bool(self.password and self.other) and self.wire.on, True, 19, ENTER):
            self.change_password()
        elif ui.button((680, 380, 160, 50), "Sign out", size=18):
            self.sign_out()
        elif ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.view = self.password = self.other = ""

    @property
    def my_look(self):
        cfg = self.app.settings
        return cfg.me[2], cfg.me[3], cfg.face

    def draw_people(self):
        """The left page: who is online, each with a button to invite them."""
        ui, wire = self.ui, self.wire
        ui.text("Online now", 92, 212, "handb", 28, INK)
        others = self.others
        shown, more = self.page("people", others, 7)
        if more and ui.button((484, 192, 84, 38), "More", size=16, ink=True):
            self.turn("people")
        if not others:
            ui.text("Nobody else right now." if wire.on else "", 92, 268, "ui", 18, FADED)
        for i, p in enumerate(shown):
            y = 268 + 52 * i
            self.draw_face(112, y, p["name"], p["body"], p["pips"])
            ui.text(p["name"], 144, y - 2, "handb", 20, INK)
            ui.line(92, y + 25, 568, y + 25, PAPER_LINE)
            ui.text(STATES.get(p["state"], ""), 474, y, "ui", 16, FADED, "midright")
            label, able = self.invite_button(p)
            if ui.button((484, y - 19, 84, 38), label, able, size=16, ink=True):
                self.invite(p["name"])

    def draw_talk(self, lines, top, empty):
        """The chat on the right page, from top down."""
        ui, wire = self.ui, self.wire
        if lines:
            ui.chat(lines, 680, 594, 500, 594 - top, 18, CREAM, PALE, wire.looks)
        else:
            ui.text(empty, 680, top + 22, "ui", 18, PALE)
        self.draft = ui.typing(self.draft, 200)
        room = 54 if ui.emotes else 0
        ui.field((680, 610, 400 - room, 48), self.draft, True, "Say something")
        if room and ui.emotes.button((1034, 611, 48, 46), "room" if wire.room is not None else "hall"):
            return
        if (ui.button((1090, 611, 90, 46), "Send", bool(self.draft.strip()) and wire.on, True, 17)
                or ui.take(ENTER) and self.draft.strip() and wire.on):
            self.send()

    def draw_hall(self):
        ui, wire = self.ui, self.wire
        self.draw_people()
        if self.can_choose:
            ui.face(112, 652, 44, self.my_look)
            ui.text("your avatar", 144, 651, "ui", 17, FADED)
            if ui.button((388, 632, 180, 40), "Another avatar", size=16, ink=True):
                self.choose_face()
        ui.text("Games", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        shown, more = self.page("rooms", wire.rooms, 3)
        if more and ui.button((1096, 192, 84, 38), "More", size=16):
            self.turn("rooms")
        if not wire.rooms:
            ui.text("None right now. Start one, or invite someone.", 680, 276, "ui", 18, PALE)
        for i, room in enumerate(shown):
            y = 280 + 54 * i
            who, state, label = self.room_lines(room)
            ui.text(ui.fit(who, "bold", 18, 380), 680, y - 10, "bold", 18)
            ui.text(state, 680, y + 13, "ui", 16, PALE)
            look_on = room["watch"] and not room["mine"]
            if ui.button((1080, y - 20, 100, 40), "Watch" if look_on else label, wire.on and (room["open"] or room["mine"] or look_on), True, 17):
                wire.watch(room["room"]) if look_on else wire.join(room["room"])
        top = 262 + 54 * max(1, len(shown))
        ui.line(680, top, 1180, top, RULE, 2)
        self.draw_talk(wire.hall_chat, top + 8, "Everyone who is online can read what you say here.")
        if ui.button((982, 716, 240, 60), "New game", wire.on, True, 23):
            self.choose_game()
        elif ui.button((58, 722, 160, 50), "Back", size=18, key=(pygame.K_ESCAPE,)):
            self.back()
        elif ui.button((230, 722, 130, 50), "Account", size=18):
            self.view, self.focus = "account", None

    def draw_room(self):
        ui, wire = self.ui, self.wire
        n = len(wire.players)
        if self.view == "people":
            self.draw_people()
            if ui.button((92, 632, 220, 46), "Done", size=18, ink=True):
                self.view = ""
        else:
            ui.text("Players", 92, 212, "handb", 28, INK)
            for i, (name, cpu, body, pips, _) in enumerate(wire.players):
                y = 264 + 58 * i
                if cpu:
                    ui.face(112, y, 40, (body, pips, ""))
                else:
                    self.draw_face(112, y, name, body, pips)
                ui.text(name, 144, y - 2, "handb", 21, INK)
                if i == wire.you and self.can_choose and ui.button((300, y - 19, 130, 38), "Avatar", wire.on, size=16, ink=True):
                    self.choose_face()
                ui.line(92, y + 26, 568, y + 26, PAPER_LINE)
                ui.text(self.seat_note(i), 490 if wire.runs else 568, y, "ui", 17, FADED, "midright")
                if wire.runs and i != wire.you and ui.button((506, y - 20, 62, 40), "×", wire.on, size=22, ink=True):
                    wire.say(t="kick", seat=i)
            if self.sides:
                ui.text("Partners", 92, 512, "handb", 22, INK)
                for k, pair in enumerate(self.sides):
                    ui.text(ui.fit(pair, "hand", 19, 290), 92, 544 + 28 * k, "hand", 19, INK)
                if self.can_swap and ui.button((400, 530, 168, 44), "Change partners", wire.on, size=17, ink=True):
                    wire.say(t="swap")
            if not wire.full:
                if ui.button((92, 632, 220, 46), "Invite someone", wire.on, size=18, ink=True):
                    self.view = "people"
                elif wire.runs and ui.button((324, 632, 220, 46), "Add computer", wire.on, size=18, ink=True):
                    self.add_computer()

        ui.text("Chat", 680, 214, "display", 26)
        ui.line(680, 246, 1180, 246, RULE, 2)
        self.draw_talk(wire.chat, 256, "Only the players in this game can read what you say here.")
        if ui.button((58, 722, 160, 50), "Leave", size=18, key=(pygame.K_ESCAPE,)):
            wire.leave()
        elif ui.button((230, 722, 130, 50), "Scoring" if wire.game == "dice" else "Rules", size=18):
            self.app.overlay = "scoring"
        elif wire.runs:
            if ui.button((982, 716, 240, 60), "Start game", self.enough and wire.on, True, 23):
                wire.say(t="start")
        elif not self.message:
            ui.text(f"Waiting for {wire.runner} to start…", 1222, 746, "bold", 20, BRASS, "midright")
