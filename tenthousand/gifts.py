"""Emojis that not everybody has: those given out on certain days to everyone who is signed in then, and those that are
earned with something rare. They are theirs for good.

The days and deeds are in the notes of the emoji (emojis.py). Who got one, or did what, is in gifts.json beside the server."""
import json
from datetime import date
from pathlib import Path

from .purses import put_away


def in_words(days):
    """January 1, 2027, or the first and the last day."""
    first, last = (f"{day:%B} {day.day}, {day.year}" for day in days)
    return first if first == last else f"{first} to {last}"


# what an emoji can be earned with, and what whoever did it is told
DEEDS = {"royal flush": "You scored a royal flush in Texas Hold ’Em."}


class Gifts:
    def __init__(self, path=None, today=date.today):
        self.path, self.today = path and Path(path), today
        self.got = {}                           # emoji, or a deed -> {key of the account: the day}
        self.told = {}                          # key of the account -> the emojis they have been shown
        if self.path and self.path.exists():
            data = json.loads(self.path.read_text("utf-8"))
            self.got = {str(emoji): {str(key): str(day) for key, day in who.items()} for emoji, who in data["got"].items()}
            self.told = {str(key): [str(emoji) for emoji in emojis] for key, emojis in data["told"].items()}

    def save(self):
        if self.path:
            put_away(self.path, {"got": self.got, "told": self.told})

    def give(self, limited, here):
        """here: {key of the account: a day on which they were signed in}. Returns [(key, emoji)] of what is new."""
        new = []
        for emoji, (first, last) in limited.items():
            for key, day in here.items():
                if first.isoformat() <= day <= last.isoformat() and not self.has(key, emoji):
                    self.got.setdefault(emoji, {})[key] = day
                    new.append((key, emoji))
        if new:
            self.save()
        return new

    def did(self, key, deed):
        """Remember it, also if there is no emoji for it yet. True if it is new."""
        if deed not in DEEDS or self.has(key, deed):
            return False
        self.got.setdefault(deed, {})[key] = self.today().isoformat()
        self.save()
        return True

    def has(self, key, emoji):
        return key in self.got.get(emoji, {})

    def news(self, key, limited):
        """Those they have and were not shown yet."""
        return [emoji for emoji in limited if self.has(key, emoji) and emoji not in self.told.get(key, [])]

    def tell(self, key, emoji, theirs=False):
        """They were shown it. theirs: it is known that they have it."""
        if (theirs or self.has(key, emoji)) and emoji not in self.told.get(key, []):
            self.told[key] = [*self.told.get(key, []), emoji]
            self.save()
