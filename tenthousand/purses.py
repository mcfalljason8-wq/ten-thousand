"""The purses of the pro tables: chips that last for a month.

Everyone gets some chips on each day they come, more for the first win of the day against each kind of computer
at a casual table, and plays with them at the pro tables. On the first of the month the results are written
down, whoever has the most chips then is its champion, and everyone begins again. The most anyone had at any
time in it is kept as well, but only to look at.

It is all in purses.json beside the server."""
import json
import logging
import os
import time
from datetime import date
from pathlib import Path

DAILY = 1000                                    # chips a day, unless server.json says something else
PRIZES = {"easy": .5, "medium": 1, "hard": 2}   # the first win of the day against them, times the chips of a day
KEPT = 60                                       # months
log = logging.getLogger("tenthousand")


def put_away(path, data):
    """Write a file so that there is always a whole one, whatever happens."""
    new = path.with_name(path.name + ".new")
    try:
        new.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
        for left in range(9, -1, -1):           # a virus scanner may have it open for a moment
            try:
                os.replace(new, path)
                break
            except PermissionError:
                if not left:
                    raise
                time.sleep(.02)
    except OSError:
        log.exception("could not write %s", path.name)


class Purses:
    def __init__(self, path=None, today=date.today, daily=DAILY):
        self.path, self.today, self.daily = path and Path(path), today, daily
        self.month = f"{today():%Y-%m}"
        self.people = {}        # key -> {name, look, chips, at, day, beat, high, hands, won, pot, told}
        self.past = []          # oldest first: {month, ranking: [[name, highest, at the end, look, hands]], peak: [name, chips]}
        if self.path and self.path.exists():
            data = json.loads(self.path.read_text("utf-8"))
            self.month, self.past = str(data["month"]), list(data["past"])
            for past in self.past:              # 2.5.0b had them by the highest
                past["ranking"].sort(key=lambda row: (-row[2], -row[1], row[0]))
            for key, who in data["people"].items():
                self.people[key] = {**self.new(str(who["name"])), **who}
                who = self.people[key]          # the server went down with them at a table
                who["chips"], who["at"] = int(who["chips"]) + sum(map(int, who["at"].values())), {}

    @staticmethod
    def new(name):
        return {"name": name, "look": None, "chips": 0, "at": {}, "day": "", "beat": [], "high": 0, "hands": 0,
                "won": 0, "pot": 0, "told": ""}

    def save(self):
        if self.path:
            put_away(self.path, {"month": self.month, "people": self.people, "past": self.past})

    # -- days and months --
    @property
    def month_over(self):
        return f"{self.today():%Y-%m}" > self.month

    def new_month(self):
        """Write down how it ended, and begin again. Everyone has to be up from the tables."""
        played = self.standing()
        if played:
            self.past = [*self.past, {"month": self.month, "ranking": [[w["name"], w["high"], w["chips"], w["look"], w["hands"]] for w in played[:20]],
                                      "peak": self.peak([[w["name"], w["high"]] for w in played])}][-KEPT:]
            log.info("%s won the month %s with %s chips", played[0]["name"], self.month, played[0]["chips"])
        for key, who in self.people.items():
            self.people[key] = {**self.new(who["name"]), "look": who["look"], "told": who["told"]}
        self.month = f"{self.today():%Y-%m}"
        self.save()

    def come(self, key, name, look=None):
        """Someone is here: the chips of the day, if they do not have them yet. Returns how many they got."""
        who = self.people.get(key)
        if who is None:                         # what was before their time is no news to them
            who = self.people[key] = {**self.new(name), "told": self.past[-1]["month"] if self.past else ""}
        day, got = self.today().isoformat(), 0
        changed = look is not None and look != who["look"]
        if look is not None:
            who["look"] = look
        if who["day"] != day and not self.month_over:       # not into a month that is about to end
            who["day"], who["beat"], got = day, [], self.daily
            self.add(who, got)
        if got or changed:
            self.save()
        return got

    # -- chips --
    @staticmethod
    def worth(who):
        return who["chips"] + sum(who["at"].values())

    def standing(self):
        """Everyone who played this month, the most chips first."""
        return sorted((w for w in self.people.values() if w["hands"]), key=lambda w: (-self.worth(w), -w["high"], w["name"]))

    @staticmethod
    def peak(rows):
        """[name, chips] of who had the most at any time."""
        return list(max(rows, key=lambda row: row[1])[:2])

    def add(self, who, chips):
        who["chips"] += chips
        who["high"] = max(who["high"], self.worth(who))

    def has(self, key):
        return self.people[key]["chips"] if key in self.people else 0

    def sit(self, key, room, chips):
        """Buy in at a table. False if there are not enough chips for it."""
        who = self.people.get(key)
        if not who or who["chips"] < chips:
            return False
        who["chips"] -= chips
        who["at"][str(room)] = who["at"].get(str(room), 0) + chips
        self.save()
        return True

    def hand(self, key, room, stack, won=0):
        """A hand is over, and this is what they have at the table now."""
        who = self.people[key]
        who["at"][str(room)] = stack
        who["hands"] += 1
        who["won"] += won > 0
        who["pot"], who["high"] = max(who["pot"], won), max(who["high"], self.worth(who))

    def rise(self, key, room, stack):
        """Get up from a table with these chips."""
        who = self.people[key]
        if who["at"].pop(str(room), None) is not None:
            self.add(who, stack)
            self.save()

    def beat(self, key, level):
        """A casual game against computers was won. Returns the chips for it: only the first time each day."""
        who = self.people.get(key)
        if not who or level not in PRIZES or level in who["beat"]:
            return 0
        who["beat"] = [*who["beat"], level]
        chips = int(self.daily * PRIZES[level])
        self.add(who, chips)
        self.save()
        return chips

    # -- what someone is told --
    def news(self, key):
        """The last month, if they have not been told who won it."""
        last = self.past[-1] if self.past else None
        return last if last and key in self.people and self.people[key]["told"] < last["month"] else None

    def told(self, key, month):
        if key in self.people and any(p["month"] == month for p in self.past):
            self.people[key]["told"] = max(self.people[key]["told"], month)
            self.save()

    def about(self, key):
        who = self.people[key]
        return {"chips": who["chips"], "table": sum(who["at"].values()), "daily": self.daily, "beat": who["beat"], "high": who["high"],
                "month": self.month, "hands": who["hands"], "won": who["won"], "pot": who["pot"],
                "ranking": [[w["name"], w["high"], self.worth(w)] for w in self.standing()[:8]],
                "past": [[p["month"], p["ranking"][0][0], p["ranking"][0][2]] for p in self.past[-12:]],
                "peaks": [p.get("peak") or self.peak(p["ranking"]) for p in self.past[-12:]], "news": self.news(key)}
