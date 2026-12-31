"""Who has beaten the computer at which level of which game, and with that won the set of pictures for it.

One win is enough, against one computer or more. It is all in wins.json beside the server."""
import json
from datetime import date
from pathlib import Path

from .net import SETS
from .purses import put_away


class Wins:
    def __init__(self, path=None, today=date.today):
        self.path, self.today = path and Path(path), today
        self.won = {s: {} for s in SETS}        # set -> {key of the account: the day}
        self.told = {}                          # key -> the sets they have been shown
        if self.path and self.path.exists():
            data = json.loads(self.path.read_text("utf-8"))
            for s, who in data["won"].items():
                self.won[s] = {str(key): str(day) for key, day in who.items()}
            self.told = {str(key): [str(s) for s in sets] for key, sets in data["told"].items()}

    def save(self):
        if self.path:
            put_away(self.path, {"won": self.won, "told": self.told})

    def add(self, key, game, level):
        """The set they have won with this, or None if there is none or they have it."""
        s = f"{game}-{level}"
        if s not in SETS or key in self.won[s]:
            return None
        self.won[s][key] = self.today().isoformat()
        self.save()
        return s

    def of(self, key):
        return [s for s in SETS if key in self.won[s]]

    def news(self, key, there):
        """What they have won and not been shown yet. Its pictures may have been made only later."""
        return [s for s in self.of(key) if s in there and s not in self.told.get(key, [])]

    def tell(self, key, s):
        if s in SETS and key in self.won[s] and s not in self.told.get(key, []):
            self.told[key] = [*self.told.get(key, []), s]
            self.save()
