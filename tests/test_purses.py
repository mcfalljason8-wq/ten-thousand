"""The purses of the pro tables: days, prizes, months."""
import json
from datetime import date

from tenthousand.purses import Purses


class Day:
    now = date(2026, 12, 30)

    def __call__(self):
        return self.now


def made(tmp_path=None, daily=1000):
    day = Day()
    return Purses(tmp_path and tmp_path / "purses.json", day, daily), day


def test_chips_every_day_and_for_the_first_wins():
    purses, day = made()
    assert purses.come("ann", "Ann") == 1000 and purses.come("ann", "Ann") == 0
    assert [purses.beat("ann", level) for level in ("easy", "easy", "medium", "hard", "hard", "x")] == [500, 0, 1000, 2000, 0, 0]
    assert purses.has("ann") == 4500 and purses.beat("nobody", "easy") == 0
    day.now = date(2026, 12, 31)
    purses.daily = 300
    assert purses.come("ann", "Ann") == 300 and purses.beat("ann", "easy") == 150


def test_buying_in_and_the_highest_there_was():
    purses, _ = made()
    purses.come("ann", "Ann")
    assert not purses.sit("ann", 1, 1001) and purses.sit("ann", 1, 600) and purses.has("ann") == 400
    purses.hand("ann", 1, 1500, 900)
    purses.hand("ann", 1, 200)
    purses.rise("ann", 1, 150)
    purses.rise("ann", 1, 150)
    about = purses.about("ann")
    assert (about["chips"], about["table"], about["high"], about["hands"], about["won"], about["pot"]) == (550, 0, 1900, 2, 1, 900)


def test_the_first_of_the_month(tmp_path):
    purses, day = made(tmp_path)
    for name in ("Ann", "Bo", "Cy"):
        purses.come(name.lower(), name, [[1, 2, 3], [4, 5, 6], "star", ""])
    purses.sit("bo", 1, 500)
    purses.hand("bo", 1, 900)
    purses.rise("bo", 1, 0)
    purses.sit("ann", 1, 500)
    purses.hand("ann", 1, 700)
    purses.rise("ann", 1, 700)
    assert not purses.month_over
    day.now = date(2027, 1, 1)
    assert purses.month_over
    purses.new_month()
    assert [row[:3] for row in purses.past[-1]["ranking"]] == [["Ann", 1200, 1200], ["Bo", 1400, 500]], "Cy never played"
    about = purses.about("ann")
    assert about["past"] == [["2026-12", "Ann", 1200]] and about["peaks"] == [["Bo", 1400]], "the champion has the most at the end"
    purses.come("cy", "Cy")
    purses.come("new", "New")
    assert purses.has("cy") == 1000 and purses.has("bo") == 0 and purses.come("bo", "Bo") == 1000
    assert purses.news("cy")["month"] == "2026-12" and purses.news("new") is None
    purses.told("cy", "2026-12")
    purses.told("ann", "2999-01")
    again = Purses(tmp_path / "purses.json", day)
    assert again.news("cy") is None and again.news("ann") and again.month == "2027-01"
    day.now = date(2027, 3, 1)
    again.new_month()
    assert len(again.past) == 1, "nobody played, so nobody won"


def test_months_written_by_the_first_test_version(tmp_path):
    file, day = tmp_path / "purses.json", Day()
    file.write_text(json.dumps({"month": "2026-12", "people": {}, "past": [
        {"month": "2026-11", "ranking": [["Bo", 1400, 500, None, 3], ["Ann", 1200, 1200, None, 2]]}]}), "utf-8")
    purses = Purses(file, day)
    purses.come("ann", "Ann")
    about = purses.about("ann")
    assert about["past"] == [["2026-11", "Ann", 1200]] and about["peaks"] == [["Bo", 1400]]


def test_chips_at_a_table_count_for_the_standing():
    purses, _ = made()
    for name in ("Ann", "Bo"):
        purses.come(name.lower(), name)
        purses.sit(name.lower(), 1, 900)
    purses.hand("ann", 1, 1500)
    purses.hand("ann", 1, 700)
    purses.hand("bo", 1, 1100)
    assert purses.about("ann")["ranking"] == [["Bo", 1200, 1200], ["Ann", 1600, 800]]


def test_the_server_going_down_costs_nobody_their_chips(tmp_path):
    purses, day = made(tmp_path)
    purses.come("ann", "Ann")
    purses.sit("ann", 7, 800)
    assert json.loads((tmp_path / "purses.json").read_text("utf-8"))["people"]["ann"]["chips"] == 200
    assert Purses(tmp_path / "purses.json", day).has("ann") == 1000
