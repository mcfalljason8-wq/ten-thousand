"""All-time records, kept in a small file between games."""
import json
import os
from datetime import date

# key -> (title, True when a lower number is better)
DICE = {"level": ("Hardest computer beaten", False),
        "roll": ("Highest single roll", False),
        "turn": ("Highest combined roll", False),
        "win": ("Highest win", False),
        "margin": ("Biggest winning margin", False),
        "close": ("Closest win", True),
        "quick": ("Quickest win", True),
        "hot": ("Most hot dice in a turn", False),
        "bust": ("Biggest bust", False),
        "free": ("Highest free roll", False)}
RUMMY = {"r_level": ("Hardest computer beaten", False),
         "r_win": ("Highest win", False),
         "r_margin": ("Biggest winning margin", False),
         "r_close": ("Closest win", True),
         "r_quick": ("Quickest win", True),
         "r_round": ("Best round", False),
         "r_left": ("Most points left in a hand", False),
         "r_take": ("Most cards picked up at once", False)}
KINDS = {**DICE, **RUMMY}
PAGES = {"dice": ("10,000", DICE), "rummy": ("Rummy", RUMMY)}
LEVELS = "easy", "medium", "hard"       # their records are 1, 2 and 3


def shown(kind, value):
    """A record in words."""
    if kind in ("level", "r_level"):
        return LEVELS[max(1, min(3, value)) - 1].title()
    unit = {"quick": "turn", "r_quick": "round", "r_take": "card"}.get(kind)
    return f"{value:,}" + (f" {unit}{'' if value == 1 else 's'}" if unit else "")


def beats(kind, value, old):
    return old is None or (value < old if KINDS[kind][1] else value > old)


class Records:
    def __init__(self, path):
        self.path = path
        self.best = {}                  # kind -> {value, name, detail, date}
        try:
            data = json.loads(path.read_text("utf-8"))
            self.best = {k: {"value": int(data[k]["value"]), "name": str(data[k]["name"]),
                             "detail": str(data[k]["detail"]), "date": str(data[k]["date"])}
                         for k in KINDS if k in data}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            try:                        # set a damaged file aside, never write over it
                os.replace(path, path.with_suffix(".damaged.json"))
            except OSError:
                pass

    def value(self, kind):
        return self.best[kind]["value"] if kind in self.best else None

    def offer(self, kind, value, name, detail=""):
        """Store value if it beats the record. A tie leaves the first holder in place."""
        if not beats(kind, value, self.value(kind)):
            return False
        self.best[kind] = {"value": value, "name": name, "detail": detail,
                           "date": date.today().isoformat()}
        self.save()
        return True

    def clear(self, kinds):
        """Forget these; the other game keeps its own."""
        self.best = {k: best for k, best in self.best.items() if k not in kinds}
        self.save()

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(self.best, indent=1), "utf-8")
            os.replace(draft, self.path)
        except OSError:
            pass
