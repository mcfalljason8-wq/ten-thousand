"""All-time records, kept in a small file between games."""
import json
import os
from datetime import date

# key -> (title, True when a lower number is better)
KINDS = {"roll": ("Highest single roll", False),
         "turn": ("Highest combined roll", False),
         "win": ("Highest win", False),
         "margin": ("Biggest winning margin", False),
         "close": ("Closest win", True),
         "quick": ("Quickest win", True),
         "hot": ("Most hot dice in a turn", False),
         "bust": ("Biggest bust", False),
         "free": ("Highest free roll", False)}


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

    def clear(self):
        self.best = {}
        self.save()

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(self.best, indent=1), "utf-8")
            os.replace(draft, self.path)
        except OSError:
            pass
